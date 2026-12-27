#!/usr/bin/env bash
# restore.sh [backup file]: load a backup into the running site. Without a file, use the
# newest one in BACKUP_DIR; without any backup, create accounts so that somebody can sign in.
source "$(dirname "$0")/lib.sh"

agent="$here/../edge-router/agent"
sql() { docker exec "$DB_CONTAINER" psql -U postgres -d "$DB_NAME" -qAt -c "$1"; }

file="${1:-}"
if [[ -n "$file" ]]; then
	name="$file"
	sum="$(sha256sum "$file" | cut -d' ' -f1)"
elif [[ -f "$BACKUP_DIR/latest" ]]; then
	read -r name sum <"$BACKUP_DIR/latest"
fi

if [[ -n "${sum:-}" ]]; then
	if [[ "$(sql "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = '$DB_NAME'")" = "$sum" ]]; then
		echo "==> 已經在使用備份 $name"
		exit 0
	fi
	echo "==> 匯入備份 $name"
	"$agent/host.sh" stop
	if [[ -n "$file" ]]; then
		stamp="$(date -u +%Y%m%dT%H%M%SZ)"
		mkdir -p "$BACKUP_DIR/minute"
		copy="$BACKUP_DIR/minute/$stamp.dump"
	fi
	if ! { [[ -z "$file" ]] || cp "$file" "$copy"; } || ! "$agent/take-over.sh" "$sum"; then
		[[ -z "$file" ]] || rm -f "$copy"
		"$agent/host.sh" start
		fail "匯入失敗，仍使用原本的資料庫"
	fi
	[[ -z "$file" ]] || echo "$stamp $sum" >"$BACKUP_DIR/latest"
	"$agent/host.sh" start
elif [[ "$(sql 'SELECT count(*) FROM users')" = 0 ]]; then
	echo "==> 沒有備份，建立可以登入的帳號"
	for account in teacher student-{1..5}; do echo "$account $(openssl rand -hex 8)"; done >"$runtime/accounts.txt"
	docker compose -f "$here/../prod/docker-compose.backend.yml" exec -T backend \
		uv run --frozen python -c "$(cat "$here/accounts.py")" <"$runtime/accounts.txt"
	echo "帳號與密碼：$runtime/accounts.txt"
fi
