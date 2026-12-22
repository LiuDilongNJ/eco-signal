import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if not (ROOT / "deploy.sh").exists():
    pytest.skip(f"Deployment entrypoint not found at {ROOT / 'deploy.sh'}", allow_module_level=True)

# Model only the Docker boundary; execute the real entrypoints and their error handling.
DOCKER = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with open('commands.jsonl', 'a') as log:
    log.write(json.dumps(args) + '\n')
if args[:1] == ['info']:
    print('/var/lib/docker')
elif args[:1] == ['run'] and 'alpine:3.22' in args:
    print('/dev/test 100000000 10000000 ' + os.getenv('STORAGE_FREE_KIB', '90000000') + ' 10% /docker')
elif '--help' in args and 'prune' in args:
    if not os.getenv('UNSUPPORTED_PRUNE'):
        print('--filter --keep-storage')
        if os.getenv('LARGE_DOCKER_OUTPUT'):
            print(('help-line-' + 'x' * 120 + '\n') * 2000, flush=True)
elif '--environment' in args:
    if os.getenv('FAIL_CONFIG'):
        sys.exit(15)
    print('INSECTS_MODEL_MODE=' + os.getenv('INSECTS_MODEL_MODE', 'download'))
    print('STACK_NAME=tls-test\nDOMAIN=app.test\nENABLE_HTTPS=' + os.getenv('ENABLE_HTTPS', 'true') + '\nHTTPS_MODE=' + os.getenv('HTTPS_MODE', 'static') + '\nTLS_CERT_FILE=' + os.getcwd() + '/cert.pem\nTLS_KEY_FILE=' + os.getcwd() + '/key.pem')
elif args[0] == 'inspect':
    if '-f' in args:
        template = args[args.index('-f') + 1]
        if 'tls-mode' in template:
            print('static')
        elif 'working_dir' in template:
            print(os.getcwd())
        else:
            print('app.test')
    else:
        print(json.dumps([{"Config":{"Labels":{"ecosignal.tls-mode":"static","ecosignal.domain":"app.test","com.docker.compose.project.working_dir":os.getcwd()}}}]))
elif 'ps' in args and '-q' in args:
    print('geo-init-test' if 'geo_init' in args else 'frontend-test')
    if 'geo_init' in args and os.getenv('LARGE_DOCKER_OUTPUT'):
        print(('extra-container-id-' + 'x' * 120 + '\n') * 2000, flush=True)
elif args[:1] == ['wait']:
    print(os.getenv('GEO_INIT_EXIT', '0'))
if 'prune' in args and '--help' not in args and os.getenv('FAIL_PRUNE'):
    sys.exit(1)
if 'install' in args and os.getenv('FAIL_INSTALL'):
    sys.exit(1)
if 'nginx' in args and '-t' in args and os.getenv('FAIL_NGINX') and not Path('failed').exists():
    Path('failed').touch()
    sys.exit(1)
if 'probe' in args and os.getenv('FAIL_PROBE') and not Path('failed').exists():
    Path('failed').touch()
    sys.exit(1)
if args[:2] == ['image', 'inspect'] and os.getenv('FAIL_IMAGE'):
    sys.exit(1)
if 'check-expiry' in args:
    sys.exit(int(os.getenv('CHECK_EXIT', '0')))
'''


@pytest.fixture(params=['bash', 'powershell'] if shutil.which('pwsh') else ['bash'])
def entrypoint(request, tmp_path):
    shutil.copy(ROOT / 'deploy.sh', tmp_path)
    shutil.copy(ROOT / 'deploy.ps1', tmp_path)
    (tmp_path / 'test-entry.ps1').write_text('$env:PATH = "$PSScriptRoot/bin" + [IO.Path]::PathSeparator + $env:PATH\n& "$PSScriptRoot/deploy.ps1" @args\nexit $LASTEXITCODE\n')
    shutil.copytree(ROOT / 'scripts/tls', tmp_path / 'scripts/tls')
    shutil.copytree(ROOT / 'scripts/storage', tmp_path / 'scripts/storage')
    (tmp_path / 'cert.pem').write_text('source certificate')
    (tmp_path / 'key.pem').write_text('source key')
    (tmp_path / 'bin').mkdir()
    (tmp_path / 'maintenance').mkdir()
    docker = tmp_path / 'bin/docker'
    docker.write_text(DOCKER)
    docker.chmod(0o755)
    def run(action='reload', flags=(), **extra):
        arguments = {'reload': '--reload-certs', 'check': '--check-certs', 'dry': '--dry-run', 'maintenance': '--maintenance'} if request.param == 'bash' else {'reload': '-ReloadCerts', 'check': '-CheckCerts', 'dry': '-DryRun', 'maintenance': '-Maintenance'}
        command = ['bash', str(tmp_path / 'deploy.sh')] if request.param == 'bash' else ['pwsh', '-NoProfile', '-File', str(tmp_path / 'test-entry.ps1')]
        if action != "deploy":
            command.append(arguments[action])
        if action == 'maintenance':
            command.append('status')
        options = {'pull': ['--pull'], 'geo': ['--geo-db'], 'unlock': ['--force-unlock'], 'prune': ['--prune-build-cache']} if request.param == 'bash' else {'pull': ['-Pull'], 'geo': ['-GeoDb'], 'unlock': ['-ForceUnlock'], 'prune': ['-PruneBuildCache']}
        for flag in flags:
            command.extend(options[flag] if flag in options else [arguments[flag]])
            if flag == 'maintenance':
                command.append('status')
        result = subprocess.run(command, cwd=tmp_path, env={**os.environ, 'PATH': str(tmp_path / 'bin') + ':' + os.environ['PATH'], 'STACK_NAME': 'tls-test', 'DOMAIN': 'app.test', 'ENABLE_HTTPS': 'true', 'HTTPS_MODE': 'static', 'TLS_CERT_FILE': str(tmp_path / 'cert.pem'), 'TLS_KEY_FILE': str(tmp_path / 'key.pem'), 'MEDIA_STORAGE_MODE': 'managed', **extra}, capture_output=True, text=True)
        assert (tmp_path / 'commands.jsonl').exists(), result.stdout + result.stderr
        commands = [json.loads(line) for line in (tmp_path / 'commands.jsonl').read_text().splitlines()]
        return result, commands
    run.shell = request.param
    return tmp_path, run


@pytest.fixture
def installed_entrypoint(entrypoint):
    path, run = entrypoint
    (path / '.deploy/tls').mkdir(parents=True)
    (path / '.deploy/tls/cert.pem').write_text('installed certificate')
    (path / 'cert.pem').unlink()
    (path / 'key.pem').unlink()
    return path, run


@pytest.mark.parametrize('status,expected', [(0, 0), (2, 2), (1, 1), (125, 1)])
def test_check_returns_status_without_deployment_changes(installed_entrypoint, status, expected):
    path, run = installed_entrypoint
    before = (path / '.deploy/tls/cert.pem').read_bytes()
    result, commands = run('check', CHECK_EXIT=str(status))
    assert result.returncode == expected, result.stdout + result.stderr
    check = next(command for command in commands if 'check-expiry' in command)
    assert check[check.index('--network') + 1] == 'none'
    assert any('target=/state,readonly' in part for part in check)
    assert not any('key.pem' in part or '/source' in part for part in check)
    assert not any(any(action in command for action in ['build', 'install', 'restore', 'validate', 'probe', 'up', 'stop', 'reload']) for command in commands)
    assert (path / '.deploy/tls/cert.pem').read_bytes() == before
    assert not (path / '.deploy/deploy.lock').exists()
    assert not (path / 'maintenance/maintenance.flag').exists()


def test_check_does_not_create_state_when_certificate_missing(entrypoint):
    path, run = entrypoint
    result, commands = run('check')
    assert result.returncode == 1
    assert 'Installed TLS certificate not found' in result.stderr
    assert not any('run' in command for command in commands)
    assert not (path / '.deploy').exists()


def test_check_rejects_missing_tool_without_building(installed_entrypoint):
    _, run = installed_entrypoint
    result, commands = run('check', FAIL_IMAGE='true')
    assert result.returncode == 1
    assert 'TLS tool image is missing' in result.stderr
    assert not any('build' in command or 'run' in command for command in commands)


def test_check_keeps_existing_deployment_lock(installed_entrypoint):
    path, run = installed_entrypoint
    lock = path / '.deploy/deploy.lock'
    lock.mkdir()
    (lock / 'owner').write_text('running deployment')
    result, commands = run('check')
    assert result.returncode == 1
    assert 'Deployment is in progress' in result.stderr
    assert (lock / 'owner').read_text() == 'running deployment'
    assert not any('run' in command for command in commands)


@pytest.mark.parametrize('flag', ['reload', 'dry', 'pull', 'geo', 'unlock', 'maintenance'])
def test_check_rejects_combined_deployment_actions(installed_entrypoint, flag):
    path, run = installed_entrypoint
    result, commands = run('check', flags=(flag,))
    assert result.returncode == 1
    assert not any('run' in command or 'build' in command for command in commands)
    assert not (path / '.deploy/deploy.lock').exists()


@pytest.mark.parametrize('env', [{'ENABLE_HTTPS': 'false'}, {'HTTPS_MODE': 'letsencrypt'}, {'ENABLE_HTTPS': 'invalid'}, {'FAIL_CONFIG': 'true'}])
def test_check_returns_error_for_invalid_configuration(installed_entrypoint, env):
    _, run = installed_entrypoint
    result, commands = run('check', **env)
    assert result.returncode == 1
    assert not any('run' in command or 'build' in command for command in commands)


def test_reload_only_touches_certificate_service(entrypoint):
    path, run = entrypoint
    result, commands = run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert any('install' in command for command in commands)
    assert any('nginx' in command and 'reload' in command for command in commands)
    assert any('probe' in command for command in commands)
    assert not any('up' in command or 'stop' in command for command in commands)
    assert not (path / '.deploy/deploy.lock').exists()
    assert not (path / 'maintenance/maintenance.flag').exists()


@pytest.mark.parametrize('failure', ['FAIL_NGINX', 'FAIL_PROBE'])
def test_reload_failure_restores_and_returns_nonzero(entrypoint, failure):
    path, run = entrypoint
    result, commands = run(**{failure: 'true'})
    assert result.returncode != 0
    assert any('restore' in command for command in commands)
    assert not (path / '.deploy/deploy.lock').exists()


def test_install_validation_failure_does_not_restore_stale_backup(entrypoint):
    _, run = entrypoint
    result, commands = run(FAIL_INSTALL='true')
    assert result.returncode != 0
    assert not any('restore' in command for command in commands)


def test_reload_cannot_race_an_active_deployment(entrypoint):
    path, run = entrypoint
    (path / '.deploy/deploy.lock').mkdir(parents=True)
    result, commands = run()
    assert result.returncode != 0
    assert 'Another deployment may be running' in (result.stdout + result.stderr)
    assert not any('install' in command for command in commands)
    assert (path / '.deploy/deploy.lock').exists()


def test_lock_creation_fails_clearly_when_lock_path_is_a_file(entrypoint):
    path, run = entrypoint
    (path / '.deploy').mkdir()
    (path / '.deploy/deploy.lock').write_text('not a dir')
    result, _ = run('dry')
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert 'Failed to create deployment lock directory' in output
    assert 'Another deployment may be running' not in output
    assert '--force-unlock' not in output
    assert '-ForceUnlock' not in output


def test_lock_creation_permission_error_is_not_reported_as_active_deployment(entrypoint):
    path, run = entrypoint
    if os.geteuid() == 0:
        # Container tests run as root, which bypasses 0555 directory permissions; drop to nobody under /tmp.
        with tempfile.TemporaryDirectory(dir='/tmp') as tmpdir:
            workdir = Path(tmpdir)
            shutil.copytree(path, workdir, dirs_exist_ok=True)
            for root_dir, dirs, files in os.walk(workdir):
                for d in dirs:
                    (Path(root_dir) / d).chmod(0o755)
                for f in files:
                    (Path(root_dir) / f).chmod(0o644)
            (workdir / 'bin/docker').chmod(0o755)
            home = workdir / 'home'
            home.mkdir()
            workdir.chmod(0o777)
            home.chmod(0o777)

            state = workdir / '.deploy'
            state.mkdir()
            state.chmod(0o555)

            command = (
                ['bash', str(workdir / 'deploy.sh'), '--dry-run']
                if run.shell == 'bash'
                else ['pwsh', '-NoProfile', '-File', str(workdir / 'test-entry.ps1'), '-DryRun']
            )
            env = {
                **os.environ,
                'HOME': str(home),
                'XDG_CONFIG_HOME': str(home),
                'XDG_DATA_HOME': str(home),
                'PATH': str(workdir / 'bin') + ':' + os.environ['PATH'],
                'STACK_NAME': 'tls-test',
                'DOMAIN': 'app.test',
                'ENABLE_HTTPS': 'true',
                'HTTPS_MODE': 'static',
                'TLS_CERT_FILE': str(workdir / 'cert.pem'),
                'TLS_KEY_FILE': str(workdir / 'key.pem'),
                'MEDIA_STORAGE_MODE': 'managed',
            }
            result = subprocess.run(command, cwd=workdir, env=env, user='nobody', capture_output=True, text=True)
            assert not (state / 'deploy.lock').exists()
    else:
        state = path / '.deploy'
        state.mkdir()
        state.chmod(0o555)
        try:
            result, _ = run('dry')
        finally:
            state.chmod(0o755)
        assert not (state / 'deploy.lock').exists()

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert 'Another deployment may be running' not in output
    assert '--force-unlock' not in output
    assert '-ForceUnlock' not in output
    assert 'Failed to create deployment lock directory' in output
    assert 'denied' in output.lower()


def test_dry_run_does_not_install_or_start_services(entrypoint):
    _, run = entrypoint
    result, commands = run('dry')
    assert result.returncode == 0, result.stdout + result.stderr
    assert any('validate' in command for command in commands)
    assert not any('install' in command or 'up' in command or 'stop' in command for command in commands)


def test_http_dry_run_does_not_build_unused_tls_tool(entrypoint):
    _, run = entrypoint
    result, commands = run('dry', ENABLE_HTTPS='false')
    assert result.returncode == 0, result.stdout + result.stderr
    assert not any('build' in command or 'validate' in command for command in commands)


def test_maintenance_status_does_not_validate_or_update_certificates(entrypoint):
    _, run = entrypoint
    result, commands = run('maintenance')
    assert result.returncode == 0, result.stdout + result.stderr
    assert not any('install' in command or 'validate' in command for command in commands)


@pytest.mark.parametrize('mode', ['http', 'static', 'letsencrypt'])
def test_full_deployment_verifies_before_reporting_success(entrypoint, mode):
    path, run = entrypoint
    result, commands = run('deploy', ENABLE_HTTPS='false' if mode == 'http' else 'true', HTTPS_MODE=mode, EMAIL='admin@app.test')
    assert result.returncode == 0, result.stdout + result.stderr
    probes = [command for command in commands if 'probe' in command]
    assert len(probes) == 2
    assert '--path' not in probes[0] and '--path' in probes[1]
    assert not (path / 'maintenance/maintenance.flag').exists()
    assert 'Deployment succeeded' in result.stdout


def test_failed_full_deployment_retains_maintenance(entrypoint):
    path, run = entrypoint
    result, commands = run('deploy', FAIL_PROBE='true')
    assert result.returncode != 0
    assert (path / 'maintenance/maintenance.flag').exists()
    assert any('restore' in command for command in commands)
    assert 'Deployment succeeded' not in result.stdout


def test_deployment_warns_when_insects_disabled(entrypoint):
    _, run = entrypoint
    result, _ = run('deploy', INSECTS_MODEL_MODE='disabled')
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'Insects recognition is disabled' in result.stdout + result.stderr


def test_deployment_stops_before_build_when_docker_space_is_low(entrypoint):
    _, run = entrypoint
    result, commands = run('deploy', STORAGE_FREE_KIB='1000')
    assert result.returncode != 0
    assert 'Docker storage: total=95.4 GB free=0.0 GB required=9.5 GB' in result.stdout + result.stderr
    assert 'Insufficient Docker storage' in result.stdout + result.stderr
    assert not any('build' in command for command in commands)


def test_deployment_reports_docker_storage_in_gb(entrypoint):
    _, run = entrypoint
    result, _ = run('deploy')
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'Docker storage: total=95.4 GB free=85.8 GB required=9.5 GB' in result.stdout
    assert 'KiB' not in result.stdout + result.stderr


def test_deployment_prunes_only_project_dangling_images(entrypoint):
    _, run = entrypoint
    result, commands = run('deploy')
    assert result.returncode == 0, result.stdout + result.stderr
    prunes = [command for command in commands if 'prune' in command and '--help' not in command]
    assert len(prunes) == 1
    assert 'image' in prunes[0] and 'label=org.ecosignal.project=tls-test' in prunes[0]
    assert '--all' not in prunes[0] and '-a' not in prunes[0]


def test_builder_cleanup_requires_explicit_option(entrypoint):
    _, run = entrypoint
    result, commands = run('deploy', flags=('prune',))
    assert result.returncode == 0, result.stdout + result.stderr
    prune = next(command for command in commands if 'builder' in command and 'prune' in command and '--help' not in command)
    assert 'until=168h' in prune and '--keep-storage' in prune and '20GB' in prune


def test_dry_run_does_not_prune_storage(entrypoint):
    _, run = entrypoint
    result, commands = run('dry', flags=('prune',))
    assert result.returncode == 0, result.stdout + result.stderr
    assert not any('prune' in command for command in commands)


def test_unsupported_prune_is_skipped_without_unbounded_fallback(entrypoint):
    _, run = entrypoint
    result, commands = run('deploy', flags=('prune',), UNSUPPORTED_PRUNE='1')
    assert result.returncode == 0, result.stdout + result.stderr
    assert not any('prune' in command and '--help' not in command for command in commands)


def test_cleanup_failure_keeps_successful_deployment(entrypoint):
    _, run = entrypoint
    result, _ = run('deploy', flags=('prune',), FAIL_PRUNE='1')
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'cleanup failed' in (result.stdout + result.stderr).lower()


def test_deployment_runs_geo_init_without_abort_on_exit(entrypoint):
    _, run = entrypoint
    result, commands = run('deploy')
    assert result.returncode == 0, result.stdout + result.stderr
    geo_init_up = next(command for command in commands if 'up' in command and 'geo_init' in command)
    assert '-d' in geo_init_up
    assert '--exit-code-from' not in geo_init_up
    assert '--abort-on-container-exit' not in geo_init_up
    assert any('logs' in command and '-f' in command and 'geo_init' in command for command in commands)
    assert any(command == ['wait', 'geo-init-test'] for command in commands)
    assert 'Geo initialization completed successfully.' in result.stdout


def test_deployment_fails_when_geo_init_exits_nonzero(entrypoint):
    path, run = entrypoint
    result, commands = run('deploy', GEO_INIT_EXIT='1')
    assert result.returncode != 0
    assert (path / 'maintenance/maintenance.flag').exists()
    assert 'Geo initialization completed successfully.' not in result.stdout
    assert 'Deployment succeeded' not in result.stdout
    assert not any('prestart.sh' in part for command in commands for part in command)


def test_deployment_builds_geo_init_image_using_cache_by_default(entrypoint):
    _, run = entrypoint
    result, commands = run('deploy')
    assert result.returncode == 0, result.stdout + result.stderr
    geo_init_build = next(command for command in commands if 'build' in command and 'geo_init' in command)
    assert '--no-cache' not in geo_init_build


def test_deployment_geo_db_flag_rebuilds_geo_init_without_cache(entrypoint):
    _, run = entrypoint
    result, commands = run('deploy', flags=('geo',))
    assert result.returncode == 0, result.stdout + result.stderr
    geo_init_build = next(command for command in commands if 'build' in command and 'geo_init' in command)
    assert '--no-cache' in geo_init_build


def test_deployment_drains_large_compose_outputs_without_pipefail(entrypoint):
    _, run = entrypoint
    result, commands = run('deploy', flags=('prune',), LARGE_DOCKER_OUTPUT='1')
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'Geo initialization completed successfully.' in result.stdout
    assert any('image' in command and 'prune' in command and '--help' not in command for command in commands)
    assert any('builder' in command and 'prune' in command and '--help' not in command for command in commands)
