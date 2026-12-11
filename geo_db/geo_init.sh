#!/usr/bin/env bash
# =============================================================================
# geo_init.sh (One-shot initialization script for geo_db)
# =============================================================================

set -e

echo "[geo_init] 🚀 Monitoring database for initialization..."

PG_HOST="${GEO_DB_SERVER:-localhost}"
PG_PORT="${GEO_DB_PORT:-5432}"
PG_USER="${POSTGRES_USER:-postgres}"
PG_DB="${POSTGRES_DB:-geo_db}"
PG_PASSWORD="${POSTGRES_PASSWORD:-postgres}"
export PGPASSWORD="$PG_PASSWORD"

DATA_DIR="${GEO_DB_TMP_DIR:-/tmp/geo_data}"
SOURCE_DATA_DIR="${GEO_DB_DATA_DIR:-/data}"
READY_ZIP="${DATA_DIR}/geo_db_ready.zip"
READY_SQL="${DATA_DIR}/geo_db_ready.sql"
XR_READY_ZIP="${DATA_DIR}/col_xr_seed.zip"
XR_READY_SQL="${DATA_DIR}/col_xr_seed.sql"
GEO_BASE_TABLES=(adm_0 adm_1 adm_2 iho_sea_area)

DOWNLOAD_PROGRESS_STEP="${GEO_DB_DOWNLOAD_PROGRESS_STEP:-10}"
if ! [[ "$DOWNLOAD_PROGRESS_STEP" =~ ^[0-9]+$ ]] || [ "$DOWNLOAD_PROGRESS_STEP" -lt 1 ] || [ "$DOWNLOAD_PROGRESS_STEP" -gt 100 ]; then
    DOWNLOAD_PROGRESS_STEP=10
fi

DOWNLOAD_HEARTBEAT_INTERVAL="${GEO_DB_DOWNLOAD_HEARTBEAT_INTERVAL:-30}"
if ! [[ "$DOWNLOAD_HEARTBEAT_INTERVAL" =~ ^[0-9]+$ ]] || [ "$DOWNLOAD_HEARTBEAT_INTERVAL" -lt 1 ]; then
    DOWNLOAD_HEARTBEAT_INTERVAL=30
fi

DOWNLOAD_FALLBACK_INTERVAL="${GEO_DB_DOWNLOAD_FALLBACK_INTERVAL:-15}"
if ! [[ "$DOWNLOAD_FALLBACK_INTERVAL" =~ ^[0-9]+$ ]] || [ "$DOWNLOAD_FALLBACK_INTERVAL" -lt 1 ]; then
    DOWNLOAD_FALLBACK_INTERVAL=15
fi

DOWNLOAD_POLL_INTERVAL="${GEO_DB_DOWNLOAD_POLL_INTERVAL:-1}"
if ! [[ "$DOWNLOAD_POLL_INTERVAL" =~ ^[0-9]+([.][0-9]+)?$ ]] || ! awk -v v="$DOWNLOAD_POLL_INTERVAL" 'BEGIN { exit !(v > 0) }'; then
    DOWNLOAD_POLL_INTERVAL=1
fi

SQL_IMPORT_HEARTBEAT_INTERVAL="${GEO_DB_SQL_IMPORT_HEARTBEAT_INTERVAL:-30}"
if ! [[ "$SQL_IMPORT_HEARTBEAT_INTERVAL" =~ ^[0-9]+$ ]] || [ "$SQL_IMPORT_HEARTBEAT_INTERVAL" -lt 1 ]; then
    SQL_IMPORT_HEARTBEAT_INTERVAL=30
fi

ACTIVE_DOWNLOAD_PID=""
ACTIVE_DOWNLOAD_ERR=""
ACTIVE_SQL_PID=""

cleanup_active_processes() {
    if [ -n "$ACTIVE_DOWNLOAD_PID" ] && kill -0 "$ACTIVE_DOWNLOAD_PID" 2>/dev/null; then
        kill "$ACTIVE_DOWNLOAD_PID" 2>/dev/null || true
        wait "$ACTIVE_DOWNLOAD_PID" 2>/dev/null || true
    fi
    if [ -n "$ACTIVE_SQL_PID" ] && kill -0 "$ACTIVE_SQL_PID" 2>/dev/null; then
        kill "$ACTIVE_SQL_PID" 2>/dev/null || true
        wait "$ACTIVE_SQL_PID" 2>/dev/null || true
    fi
    if [ -n "$ACTIVE_DOWNLOAD_ERR" ] && [ -f "$ACTIVE_DOWNLOAD_ERR" ]; then
        rm -f "$ACTIVE_DOWNLOAD_ERR"
    fi
}

trap 'cleanup_active_processes; exit 130' INT
trap 'cleanup_active_processes; exit 143' TERM

until pg_isready -q -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$PG_DB"; do
  echo "[geo_init] ⏳ Waiting for database (${PG_HOST}:${PG_PORT}/${PG_DB}) to be ready..."
  sleep 2
done

run_sql() {
    PGOPTIONS="${PGOPTIONS:+$PGOPTIONS }-c client_min_messages=warning" \
        psql -q -v ON_ERROR_STOP=1 -h "$PG_HOST" -p "$PG_PORT" --username "$PG_USER" --dbname "$PG_DB" "$@"
}

# Suppress stdout table output (e.g. set_config) during bulk SQL file imports while keeping stderr warnings/errors.
run_sql_file() {
    local sql_file="$1"
    local label="${2:-SQL dump}"
    local start_ts
    start_ts=$(date +%s)
    local last_report_ts="$start_ts"

    run_sql -o /dev/null -f "$sql_file" &
    local sql_pid=$!
    ACTIVE_SQL_PID="$sql_pid"

    while kill -0 "$sql_pid" 2>/dev/null; do
        sleep "$DOWNLOAD_POLL_INTERVAL"
        if ! kill -0 "$sql_pid" 2>/dev/null; then
            break
        fi
        local now_ts
        now_ts=$(date +%s)
        if [ $(( now_ts - last_report_ts )) -ge "$SQL_IMPORT_HEARTBEAT_INTERVAL" ]; then
            echo "[geo_init] ⏳ Importing ${label} ($(( now_ts - start_ts ))s elapsed)..."
            last_report_ts="$now_ts"
        fi
    done

    local rc=0
    wait "$sql_pid" || rc=$?
    ACTIVE_SQL_PID=""
    return "$rc"
}

format_bytes() {
    awk -v b="${1:-0}" 'BEGIN {
        if (b >= 1073741824) printf "%.2f GiB", b / 1073741824;
        else if (b >= 1048576) printf "%.1f MiB", b / 1048576;
        else if (b >= 1024) printf "%.1f KiB", b / 1024;
        else printf "%d B", b;
    }'
}

render_progress_bar() {
    local pct="$1"
    local width=20
    local filled=$(( pct * width / 100 ))
    if [ "$filled" -gt "$width" ]; then
        filled="$width"
    fi
    local empty=$(( width - filled ))
    local bar=""
    local i
    for ((i = 0; i < filled; i++)); do
        bar="${bar}#"
    done
    for ((i = 0; i < empty; i++)); do
        bar="${bar}-"
    done
    printf '[%s] %3d%%' "$bar" "$pct"
}

probe_remote_size() {
    local url="$1"
    local size=""
    size=$(wget --spider --timeout=10 --tries=1 "$url" 2>&1 \
        | awk '/^Length:[[:space:]]+[0-9]+/ { print $2; exit }') || true
    if [[ "$size" =~ ^[0-9]+$ ]] && [ "$size" -gt 0 ]; then
        echo "$size"
    else
        echo "0"
    fi
}

download_file() {
    local url="$1"
    local dest="$2"
    local label
    label=$(basename "$dest")

    local total_bytes
    total_bytes=$(probe_remote_size "$url")

    if [ "$total_bytes" -gt 0 ]; then
        echo "[geo_init] ⬇️ Downloading ${label} ($(format_bytes "$total_bytes")) from ${url}..."
    else
        echo "[geo_init] ⬇️ Downloading ${label} from ${url}..."
    fi

    local err_log
    err_log=$(mktemp "${DATA_DIR}/wget.XXXXXX") || return $?
    ACTIVE_DOWNLOAD_ERR="$err_log"

    wget -nv -c -O "$dest" "$url" >/dev/null 2>"$err_log" &
    local wget_pid=$!
    ACTIVE_DOWNLOAD_PID="$wget_pid"

    local start_ts
    start_ts=$(date +%s)
    local last_report_ts="$start_ts"
    local next_pct="$DOWNLOAD_PROGRESS_STEP"

    while kill -0 "$wget_pid" 2>/dev/null; do
        sleep "$DOWNLOAD_POLL_INTERVAL"
        if ! kill -0 "$wget_pid" 2>/dev/null; then
            break
        fi

        local size=0
        if [ -f "$dest" ]; then
            size=$(wc -c < "$dest" | tr -d ' ')
        fi
        local now_ts
        now_ts=$(date +%s)
        local elapsed=$(( now_ts - start_ts ))

        if [ "$total_bytes" -gt 0 ]; then
            local pct=$(( size * 100 / total_bytes ))
            if [ "$pct" -ge 100 ]; then
                pct=99
            fi
            if [ "$pct" -ge "$next_pct" ]; then
                echo "[geo_init] $(render_progress_bar "$pct")  $(format_bytes "$size") / $(format_bytes "$total_bytes") (${elapsed}s)"
                next_pct=$(( (pct / DOWNLOAD_PROGRESS_STEP + 1) * DOWNLOAD_PROGRESS_STEP ))
                last_report_ts="$now_ts"
            elif [ $(( now_ts - last_report_ts )) -ge "$DOWNLOAD_HEARTBEAT_INTERVAL" ]; then
                echo "[geo_init] $(render_progress_bar "$pct")  $(format_bytes "$size") / $(format_bytes "$total_bytes") (${elapsed}s)"
                last_report_ts="$now_ts"
            fi
        elif [ $(( now_ts - last_report_ts )) -ge "$DOWNLOAD_FALLBACK_INTERVAL" ]; then
            echo "[geo_init] ⏳ Downloading ${label}: $(format_bytes "$size") (${elapsed}s elapsed)..."
            last_report_ts="$now_ts"
        fi
    done

    local rc=0
    wait "$wget_pid" || rc=$?
    ACTIVE_DOWNLOAD_PID=""

    if [ "$rc" -ne 0 ]; then
        if [ -s "$err_log" ]; then
            cat "$err_log" >&2
        fi
        rm -f "$err_log"
        ACTIVE_DOWNLOAD_ERR=""
        echo "[geo_init] ❌ Failed to download ${label} from ${url} (exit code ${rc})." >&2
        return "$rc"
    fi

    rm -f "$err_log"
    ACTIVE_DOWNLOAD_ERR=""

    local final_size=0
    if [ -f "$dest" ]; then
        final_size=$(wc -c < "$dest" | tr -d ' ')
    fi
    local total_elapsed=$(( $(date +%s) - start_ts ))
    if [ "$total_bytes" -gt 0 ]; then
        echo "[geo_init] $(render_progress_bar 100)  $(format_bytes "$final_size") / $(format_bytes "$total_bytes") (${total_elapsed}s)"
    fi
    echo "[geo_init] ✅ Downloaded ${label} ($(format_bytes "$final_size") in ${total_elapsed}s)."
}

table_exists() {
    run_sql -tAc "SELECT to_regclass('public.$1') IS NOT NULL"
}

table_count() {
    run_sql -tAc "SELECT COUNT(*) FROM $1"
}

is_table_ready() {
    local table_name="$1"
    local exists
    exists=$(table_exists "$table_name")
    if [ "$exists" != "t" ]; then
        echo "0"
        return
    fi

    local count
    count=$(table_count "$table_name")
    if [ "$count" -gt 0 ]; then
        echo "1"
    else
        echo "0"
    fi
}

is_geo_base_ready() {
    local table_name
    for table_name in "${GEO_BASE_TABLES[@]}"; do
        if [ "$(is_table_ready "$table_name")" != "1" ]; then
            echo "0"
            return
        fi
    done

    echo "1"
}

ensure_extensions() {
    echo "[geo_init] 🔍 Checking extensions..."
    run_sql -c "CREATE EXTENSION IF NOT EXISTS postgis;"
    run_sql -c "CREATE EXTENSION IF NOT EXISTS pg_trgm;"
}

resolve_geo_sql_source() {
    mkdir -p "$DATA_DIR" || exit $?

    if [ -f "${SOURCE_DATA_DIR}/geo_db_ready.sql" ]; then
        echo "[geo_init] 📂 Found existing SQL dump in ${SOURCE_DATA_DIR}. Using it."
        cp "${SOURCE_DATA_DIR}/geo_db_ready.sql" "$READY_SQL" || exit $?
        return 0
    fi

    if [ -f "${SOURCE_DATA_DIR}/geo_db_ready.zip" ] && unzip -t "${SOURCE_DATA_DIR}/geo_db_ready.zip" >/dev/null 2>&1; then
        echo "[geo_init] 📂 Found valid ZIP archive in ${SOURCE_DATA_DIR}. Using it."
        echo "[geo_init] 📦 Extracting SQL dump directly from ${SOURCE_DATA_DIR}/geo_db_ready.zip..."
        unzip -qo "${SOURCE_DATA_DIR}/geo_db_ready.zip" -d "$DATA_DIR" || exit $?
        return 0
    fi

    if [ -f "${SOURCE_DATA_DIR}/gadm_410-levels.gpkg" ] || [ -f "${SOURCE_DATA_DIR}/gadm_410-levels.zip" ]; then
        echo "[geo_init] 📂 Found local raw GADM source (${SOURCE_DATA_DIR}/gadm_410-levels.gpkg or .zip)."
        echo "[geo_init] ⏭️ Skipping geo SQL import; backend prestart will import raw GADM."
        return 1
    fi

    if [ -n "${GEO_DB_READY_URL}" ]; then
        download_file "${GEO_DB_READY_URL}" "$READY_ZIP" || exit $?
        echo "[geo_init] 📦 Extracting SQL dump from downloaded ZIP..."
        unzip -qo "$READY_ZIP" -d "$DATA_DIR" || exit $?
        return 0
    fi

    echo "[geo_init] ❌ No geo data source found (${SOURCE_DATA_DIR}/geo_db_ready.sql, ${SOURCE_DATA_DIR}/geo_db_ready.zip, ${SOURCE_DATA_DIR}/gadm_410-levels.gpkg, ${SOURCE_DATA_DIR}/gadm_410-levels.zip, or GEO_DB_READY_URL)."
    exit 1
}

import_geo_sql_if_needed() {
    local geo_ready="$1"
    if [ "$geo_ready" = "1" ]; then
        echo "[geo_init] ✅ Geo base tables already exist. Skipping geo SQL import."
        return
    fi

    if resolve_geo_sql_source; then
        if [ -f "$READY_SQL" ]; then
            local start_ts
            start_ts=$(date +%s)
            echo "[geo_init] 📦 Importing geo SQL dump into geo_db..."
            run_sql -c "DROP TABLE IF EXISTS iho_sea_area, adm_0, adm_1, adm_2 CASCADE;"
            run_sql_file "$READY_SQL" "geo SQL dump"
            echo "[geo_init] ✅ Geo SQL import complete ($(( $(date +%s) - start_ts ))s)."
            return
        fi

        echo "[geo_init] ❌ Geo SQL dump not found after extraction."
        exit 1
    fi
}

resolve_xr_sql_source() {
    mkdir -p "$DATA_DIR"

    if [ -f "${SOURCE_DATA_DIR}/col_xr_seed.sql" ]; then
        echo "[geo_init] 📂 Found XR seed SQL in ${SOURCE_DATA_DIR}. Using it."
        cp "${SOURCE_DATA_DIR}/col_xr_seed.sql" "$XR_READY_SQL"
        return
    fi

    if [ -f "${SOURCE_DATA_DIR}/col_xr_seed.zip" ] && unzip -t "${SOURCE_DATA_DIR}/col_xr_seed.zip" >/dev/null 2>&1; then
        echo "[geo_init] 📂 Found XR seed ZIP in ${SOURCE_DATA_DIR}. Using it."
        echo "[geo_init] 📦 Extracting XR seed from ${SOURCE_DATA_DIR}/col_xr_seed.zip..."
        unzip -qo "${SOURCE_DATA_DIR}/col_xr_seed.zip" -d "$DATA_DIR"
        return
    fi

    if [ -n "${GEO_DB_XR_SEED_URL}" ]; then
        download_file "${GEO_DB_XR_SEED_URL}" "$XR_READY_ZIP"
        echo "[geo_init] 📦 Extracting XR seed ZIP..."
        unzip -qo "$XR_READY_ZIP" -d "$DATA_DIR"
        return
    fi

    echo "[geo_init] ❌ No XR seed source found (${SOURCE_DATA_DIR}/col_xr_seed.sql, ${SOURCE_DATA_DIR}/col_xr_seed.zip, or GEO_DB_XR_SEED_URL)."
    exit 1
}

import_xr_seed_if_needed() {
    local xr_ready="$1"
    if [ "$xr_ready" = "1" ]; then
        echo "[geo_init] ✅ XR seed tables already exist. Skipping XR import."
        return
    fi

    resolve_xr_sql_source

    if [ ! -f "$XR_READY_SQL" ]; then
        echo "[geo_init] ❌ XR seed SQL not found after extraction."
        exit 1
    fi

    local start_ts
    start_ts=$(date +%s)
    echo "[geo_init] 📦 Importing XR seed into geo_db..."
    run_sql -c "DROP TABLE IF EXISTS col_xr_taxon_species, col_xr_import_run CASCADE;"
    run_sql_file "$XR_READY_SQL" "XR seed"
    echo "[geo_init] ✅ XR seed import complete ($(( $(date +%s) - start_ts ))s)."
}

cleanup() {
    rm -rf "$DATA_DIR"
    echo "[geo_init] ✨ Cleanup complete."
}

if [ "${GEO_DB_AUTO_DOWNLOAD:-false}" != "true" ]; then
    echo "[geo_init] ⏭️ GEO_DB_AUTO_DOWNLOAD is not true. Skipping."
    exit 0
fi

ensure_extensions

GEO_READY=$(is_geo_base_ready)
XR_TABLE_READY=$(is_table_ready "col_xr_taxon_species")
XR_RUN_TABLE_EXISTS=$(table_exists "col_xr_import_run")

echo "[geo_init] 📊 Geo ready=${GEO_READY}, XR species ready=${XR_TABLE_READY}, XR run table exists=${XR_RUN_TABLE_EXISTS}"

if [ "$GEO_READY" = "1" ] && [ "$XR_TABLE_READY" = "1" ] && [ "$XR_RUN_TABLE_EXISTS" = "t" ]; then
    echo "[geo_init] ✅ Geo base tables and XR seed tables already exist. Done."
    exit 0
fi

import_geo_sql_if_needed "$GEO_READY"
import_xr_seed_if_needed "$XR_TABLE_READY"

cleanup
