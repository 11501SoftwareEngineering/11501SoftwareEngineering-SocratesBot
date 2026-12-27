#!/usr/bin/env bash
source "$(dirname "$0")/lib.sh"

psql_admin() { docker exec -i "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -qAt "$@"; }

if [[ "${1:-}" = --check ]]; then
	if is_active_host; then
		echo "這台是主機，略過"
		exit 0
	fi
	files=("$BACKUP_DIR"/minute/*.dump)
	file="${files[-1]}"
	[[ -f "$file" ]] || fail "沒有備份可以檢查"
	[[ -n "$(find "$file" -mmin -5)" ]] || fail "超過 5 分鐘沒有收到新備份，最新的是 $(basename "$file")"
	database="restore_check"
	psql_admin -c "DROP DATABASE IF EXISTS $database"
	trap 'psql_admin -c "DROP DATABASE IF EXISTS $database"' EXIT
else
	file="${1:-}" database="${2:-}"
	[[ -f "$file" ]] || fail "找不到備份檔：$file"
	[[ "$database" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || fail "資料庫名稱只能用小寫英文、數字和底線"
	[[ -z "$(psql_admin -c "SELECT 1 FROM pg_database WHERE datname = '$database'")" ]] || fail "資料庫 $database 已經存在"
fi

psql_admin -c "CREATE DATABASE $database TEMPLATE template0"
docker exec -i "$DB_CONTAINER" pg_restore -U postgres -d "$database" \
	--single-transaction --exit-on-error --no-owner --no-acl <"$file"

revision="$(psql_admin -d "$database" -c 'SELECT version_num FROM alembic_version')"
users="$(psql_admin -d "$database" -c 'SELECT count(*) FROM users')"
[[ -n "$revision" ]] || fail "還原後沒有 Alembic 版本"
[[ "$users" -gt 0 ]] || fail "還原後沒有任何使用者"
echo "還原成功：$(basename "$file") → $database（版本 $revision，使用者 $users 筆）"
