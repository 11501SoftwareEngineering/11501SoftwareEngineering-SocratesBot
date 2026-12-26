#!/usr/bin/env bash
here="$(cd "$(dirname "$0")" && pwd)"
source "$here/../../backup/lib.sh"
host="${HOST_CTL:-$here/host.sh}"

sql() { docker exec -i "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -qAt "$@"; }
sha_of() { sha256sum "$1" | cut -d' ' -f1; }

find_backup() { # <sha256 | latest>
	local files=("$BACKUP_DIR"/minute/*.dump) index
	for ((index = ${#files[@]} - 1; index >= 0; index--)); do
		[[ -f "${files[index]}" ]] || break
		if [[ "$1" = latest ]] || [[ "$(sha_of "${files[index]}")" = "$1" ]]; then
			echo "${files[index]}"
			return
		fi
	done
	fail "找不到備份 $1"
}

replace_database() {
	local next="${DB_NAME}_next" previous
	previous="${DB_NAME}_before_$(date -u +%Y%m%d%H%M%S)"
	sql -c "DROP DATABASE IF EXISTS $next WITH (FORCE)"
	"$here/../../backup/restore.sh" "$1" "$next"

	trap 'sql -c "ALTER DATABASE $DB_NAME ALLOW_CONNECTIONS true" || true' EXIT
	sql <<SQL
COMMENT ON DATABASE $next IS '$2';
ALTER DATABASE $DB_NAME ALLOW_CONNECTIONS false;
SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE datname IN ('$DB_NAME', '$next');
BEGIN;
ALTER DATABASE $DB_NAME RENAME TO $previous;
ALTER DATABASE $next RENAME TO $DB_NAME;
COMMIT;
ALTER DATABASE $previous ALLOW_CONNECTIONS true;
SQL
	echo "原本的資料庫改名為 $previous"

	local old
	for old in $(sql -c "SELECT datname FROM pg_database WHERE starts_with(datname, '${DB_NAME}_before_') ORDER BY datname DESC OFFSET 3"); do
		sql -c "DROP DATABASE $old WITH (FORCE)"
	done
}

[[ "${1:-}" =~ ^([0-9a-f]{64}|latest|own)$ ]] || fail "用法：take-over.sh <sha256 | latest | own>"
if is_active_host; then fail "backend 正在執行，不能更換資料庫"; fi
if [[ "$1" = own ]]; then
	result="使用這台自己的資料庫"
else
	file="$(find_backup "$1")"
	sha="$(sha_of "$file")"
	if [[ "$(sql -c "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = '$DB_NAME'")" != "$sha" ]]; then
		replace_database "$file" "$sha"
	fi
	result="已匯入備份 $(basename "$file")"
fi

"$host" migrate
"$host" roles || echo "[warn] 監控帳號權限沒有更新，請手動執行 make monitoring-db-roles" >&2
echo "$result"
