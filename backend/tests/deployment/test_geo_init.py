import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "geo_db/geo_init.sh"
if not SCRIPT.exists():
    pytest.skip(f"Geo init script not found at {SCRIPT}", allow_module_level=True)


MOCK_PG_ISREADY = r"""#!/usr/bin/env python3
import json
import os
import sys

args = sys.argv[1:]
with open(os.environ["MOCK_LOG_FILE"], "a") as fh:
    fh.write(json.dumps({"cmd": "pg_isready", "args": args}) + "\n")
if "-q" not in args:
    print("geo_db:5432 - accepting connections")
"""

MOCK_PSQL = r"""#!/usr/bin/env python3
import json
import os
import sys
import time

args = sys.argv[1:]
with open(os.environ["MOCK_LOG_FILE"], "a") as fh:
    fh.write(
        json.dumps(
            {
                "cmd": "psql",
                "args": args,
                "pgoptions": os.environ.get("PGOPTIONS", ""),
            }
        )
        + "\n"
    )

if "-f" in args:
    duration = float(os.environ.get("MOCK_PSQL_DURATION", "0"))
    if duration > 0:
        time.sleep(duration)
    if os.environ.get("MOCK_PSQL_FAIL") == "1":
        sys.stderr.write('ERROR: syntax error at or near "BAD"\n')
        sys.exit(3)
    output_null = "-o" in args and args[args.index("-o") + 1] == "/dev/null"
    if not output_null:
        print(" set_config \n------------\n\n(1 row)")
    sys.exit(0)

if "-tAc" in args:
    sql = args[args.index("-tAc") + 1]
    if "col_xr_import_run" in sql:
        print(os.environ.get("MOCK_XR_RUN_EXISTS", "f"))
    elif "to_regclass" in sql:
        print(os.environ.get("MOCK_TABLE_EXISTS", "f"))
    elif "COUNT(*)" in sql:
        print(os.environ.get("MOCK_TABLE_COUNT", "0"))
    sys.exit(0)

if "-q" not in args:
    print('NOTICE:  extension "postgis" already exists, skipping')
"""

MOCK_WGET = r"""#!/usr/bin/env python3
import json
import os
import sys
import time
from pathlib import Path

args = sys.argv[1:]
with open(os.environ["MOCK_LOG_FILE"], "a") as fh:
    fh.write(json.dumps({"cmd": "wget", "args": args}) + "\n")

if "--spider" in args:
    if os.environ.get("MOCK_SPIDER_FAIL") == "1":
        sys.stderr.write("HTTP request sent, awaiting response... 404 Not Found\n")
        sys.exit(8)
    if os.environ.get("MOCK_SPIDER_UNSPECIFIED") == "1":
        sys.stderr.write("Length: unspecified [application/zip]\n")
        sys.exit(0)
    total = os.environ.get("MOCK_REMOTE_BYTES", "10000000")
    sys.stderr.write(f"Length: {total} (9.5M) [application/zip]\n")
    sys.exit(0)

if os.environ.get("MOCK_WGET_FAIL") == "1":
    sys.stderr.write("ERROR 404: Not Found.\n")
    sys.exit(8)

dest = Path(args[args.index("-O") + 1])
dest.parent.mkdir(parents=True, exist_ok=True)
total_bytes = int(os.environ.get("MOCK_REMOTE_BYTES", "10000000"))
duration = float(os.environ.get("MOCK_WGET_DURATION", "0.4"))
steps = 8
chunk_size = max(1, total_bytes // steps)

with open(dest, "wb") as fh:
    written = 0
    for idx in range(steps):
        if duration > 0:
            time.sleep(duration / steps)
        size = total_bytes - written if idx == steps - 1 else chunk_size
        fh.write(b"x" * size)
        fh.flush()
        written += size
"""

MOCK_UNZIP = r"""#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
with open(os.environ["MOCK_LOG_FILE"], "a") as fh:
    fh.write(json.dumps({"cmd": "unzip", "args": args}) + "\n")

if "-t" in args:
    sys.exit(0)

zip_arg = next((arg for arg in args if arg.endswith(".zip")), "")
out_dir = Path(args[args.index("-d") + 1])
out_dir.mkdir(parents=True, exist_ok=True)
sql_name = "col_xr_seed.sql" if "col_xr_seed" in zip_arg else "geo_db_ready.sql"
(out_dir / sql_name).write_text("-- mock sql\n")

if "-q" not in args and "-qo" not in args:
    print(f"Archive:  {zip_arg}")
    print(f"  inflating: {out_dir / sql_name}")
"""


@pytest.fixture
def geo_init_runner(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    log_file = tmp_path / "commands.jsonl"

    mocks = {
        "pg_isready": MOCK_PG_ISREADY,
        "psql": MOCK_PSQL,
        "wget": MOCK_WGET,
        "unzip": MOCK_UNZIP,
    }
    for name, body in mocks.items():
        exe = bin_dir / name
        exe.write_text(body)
        exe.chmod(0o755)

    def run(**extra_env):
        if log_file.exists():
            log_file.unlink()
        env = {
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "MOCK_LOG_FILE": str(log_file),
            "GEO_DB_AUTO_DOWNLOAD": "true",
            "GEO_DB_DATA_DIR": str(data_dir),
            "GEO_DB_TMP_DIR": str(work_dir),
            "GEO_DB_READY_URL": "https://example.test/geo_db_ready.zip",
            "GEO_DB_XR_SEED_URL": "https://example.test/col_xr_seed.zip",
            "GEO_DB_DOWNLOAD_POLL_INTERVAL": "0.05",
            "GEO_DB_DOWNLOAD_PROGRESS_STEP": "20",
            **extra_env,
        }
        result = subprocess.run(
            ["bash", str(SCRIPT)],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
        )
        commands = []
        if log_file.exists():
            commands = [
                json.loads(line)
                for line in log_file.read_text().splitlines()
                if line.strip()
            ]
        return result, commands

    return tmp_path, data_dir, run


def test_download_and_import_uses_quiet_commands_and_stepped_progress_bar(geo_init_runner):
    _, _, run = geo_init_runner
    result, commands = run(MOCK_WGET_DURATION="0.4", MOCK_REMOTE_BYTES="10485760")

    assert result.returncode == 0, result.stdout + result.stderr
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(lines) < 40, result.stdout

    wget_spiders = [
        c for c in commands if c["cmd"] == "wget" and "--spider" in c["args"]
    ]
    assert len(wget_spiders) == 2
    assert all("--timeout=10" in call["args"] for call in wget_spiders)

    wget_downloads = [
        c for c in commands if c["cmd"] == "wget" and "--spider" not in c["args"]
    ]
    assert len(wget_downloads) == 2
    for call in wget_downloads:
        assert "--show-progress" not in call["args"]
        assert "-nv" in call["args"]
        assert "-c" in call["args"]
        assert "-O" in call["args"]

    assert "[####################] 100%" in result.stdout
    assert "Downloaded geo_db_ready.zip" in result.stdout
    assert "Downloaded col_xr_seed.zip" in result.stdout
    assert any("%" in line and "[#" in line for line in lines)

    pg_isready_calls = [c for c in commands if c["cmd"] == "pg_isready"]
    assert pg_isready_calls and all("-q" in c["args"] for c in pg_isready_calls)

    unzip_extracts = [
        c for c in commands if c["cmd"] == "unzip" and "-t" not in c["args"]
    ]
    assert len(unzip_extracts) == 2
    assert all("-qo" in c["args"] for c in unzip_extracts)


def test_slow_sql_import_prints_heartbeat_without_noise(geo_init_runner):
    _, _, run = geo_init_runner
    result, _ = run(
        MOCK_WGET_DURATION="0",
        MOCK_PSQL_DURATION="1.2",
        GEO_DB_SQL_IMPORT_HEARTBEAT_INTERVAL="1",
        GEO_DB_DOWNLOAD_POLL_INTERVAL="0.1",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "⏳ Importing geo SQL dump (" in result.stdout
    assert "✅ Geo SQL import complete" in result.stdout


def test_invalid_poll_interval_falls_back_cleanly(geo_init_runner):
    _, _, run = geo_init_runner
    result, _ = run(
        MOCK_WGET_DURATION="0",
        GEO_DB_DOWNLOAD_POLL_INTERVAL="invalid",
    )

    assert result.returncode == 0, result.stdout + result.stderr

    psql_calls = [c for c in commands if c["cmd"] == "psql"]
    assert psql_calls
    for call in psql_calls:
        assert "-q" in call["args"]
        assert "ON_ERROR_STOP=1" in call["args"]
        assert "-c client_min_messages=warning" in call["pgoptions"]

    psql_file_calls = [c for c in psql_calls if "-f" in c["args"]]
    assert len(psql_file_calls) == 2
    for call in psql_file_calls:
        o_idx = call["args"].index("-o")
        assert call["args"][o_idx + 1] == "/dev/null"


def test_download_fallback_heartbeat_when_content_length_unavailable(geo_init_runner):
    _, _, run = geo_init_runner
    result, _ = run(
        MOCK_SPIDER_FAIL="1",
        MOCK_WGET_DURATION="1.2",
        GEO_DB_DOWNLOAD_FALLBACK_INTERVAL="1",
        GEO_DB_DOWNLOAD_POLL_INTERVAL="0.1",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "⏳ Downloading geo_db_ready.zip:" in result.stdout
    assert "✅ Downloaded geo_db_ready.zip" in result.stdout


def test_download_failure_propagates_exit_code_and_stderr(geo_init_runner):
    _, _, run = geo_init_runner
    result, _ = run(MOCK_WGET_FAIL="1")

    assert result.returncode == 8
    assert "ERROR 404: Not Found." in result.stderr
    assert "Failed to download geo_db_ready.zip" in result.stderr


def test_sql_import_failure_propagates_exit_code_and_stderr(geo_init_runner):
    _, _, run = geo_init_runner
    result, _ = run(MOCK_WGET_DURATION="0", MOCK_PSQL_FAIL="1")

    assert result.returncode == 3
    assert 'ERROR: syntax error at or near "BAD"' in result.stderr


def test_skips_when_tables_already_ready(geo_init_runner):
    _, _, run = geo_init_runner
    result, commands = run(
        MOCK_TABLE_EXISTS="t",
        MOCK_TABLE_COUNT="100",
        MOCK_XR_RUN_EXISTS="t",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "already exist. Done." in result.stdout
    assert not any(c["cmd"] in {"wget", "unzip"} for c in commands)
    assert not any(c["cmd"] == "psql" and "-f" in c["args"] for c in commands)


def test_skips_when_auto_download_disabled(geo_init_runner):
    _, _, run = geo_init_runner
    result, commands = run(GEO_DB_AUTO_DOWNLOAD="false")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "GEO_DB_AUTO_DOWNLOAD is not true. Skipping." in result.stdout
    assert not any(c["cmd"] in {"psql", "wget", "unzip"} for c in commands)


def test_local_zip_source_uses_quiet_unzip_without_wget(geo_init_runner):
    _, data_dir, run = geo_init_runner
    (data_dir / "geo_db_ready.zip").write_bytes(b"zip")
    (data_dir / "col_xr_seed.zip").write_bytes(b"zip")

    result, commands = run()

    assert result.returncode == 0, result.stdout + result.stderr
    assert not any(c["cmd"] == "wget" for c in commands)
    unzip_extracts = [
        c for c in commands if c["cmd"] == "unzip" and "-t" not in c["args"]
    ]
    assert len(unzip_extracts) == 2
    assert all("-qo" in c["args"] for c in unzip_extracts)


def test_slow_sql_import_prints_heartbeat_without_noise(geo_init_runner):
    _, _, run = geo_init_runner
    result, _ = run(
        MOCK_WGET_DURATION="0",
        MOCK_PSQL_DURATION="1.2",
        GEO_DB_SQL_IMPORT_HEARTBEAT_INTERVAL="1",
        GEO_DB_DOWNLOAD_POLL_INTERVAL="0.1",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "⏳ Importing geo SQL dump (" in result.stdout
    assert "✅ Geo SQL import complete" in result.stdout


def test_invalid_poll_interval_falls_back_cleanly(geo_init_runner):
    _, _, run = geo_init_runner
    result, _ = run(
        MOCK_WGET_DURATION="0",
        GEO_DB_DOWNLOAD_POLL_INTERVAL="invalid",
    )

    assert result.returncode == 0, result.stdout + result.stderr
