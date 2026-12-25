#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

work="$(mktemp -d)"
export DB_CONTAINER="agent-test-db-$$" COMPOSE_PROJECT="agent-test-$$" BACKUP_DIR="$work/backups"
trap 'docker rm -f "$DB_CONTAINER" >/dev/null 2>&1; rm -rf "$work"' EXIT

die() { echo "FAILED - $1" >&2; exit 1; }
sql() { docker exec -i "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -qAt "$@"; }
databases() { sql -c "SELECT count(*) FROM pg_database WHERE starts_with(datname, 'production_before_')"; }

docker run -d --name "$DB_CONTAINER" -e POSTGRES_PASSWORD=test -e POSTGRES_DB=production postgres:18-alpine >/dev/null
for _ in $(seq 60); do sql -h 127.0.0.1 -d production -c 'SELECT 1' >/dev/null 2>&1 && break; sleep 0.5; done
sql -d production <<'SQL'
CREATE TABLE alembic_version (version_num text);
INSERT INTO alembic_version VALUES ('abc123');
CREATE TABLE users (id int PRIMARY KEY, name text);
INSERT INTO users VALUES (1, '備份裡的資料');
SQL

cat >"$work/ssh" <<'SH'
#!/usr/bin/env bash
bash -c "$2"
SH
cat >"$work/host" <<SH
#!/usr/bin/env bash
echo "\$1" >>"$work/actions"
[[ ! -e "$work/fail-\$1" ]]
SH
chmod +x "$work/ssh" "$work/host"
mkdir -p "$work/repo/devops"
ln -s "$(cd ../../backup && pwd)" "$work/repo/devops/backup"
export HOST_CTL="$work/host" BACKUP_SSH="$work/ssh" BACKUP_TARGET=other@vm REMOTE_REPO="$work/repo"

output="$(./drain.sh)"
sha="${output##*sha256=}"
[[ "$(cat "$work/actions")" = stop ]] || die "drain 要先停止 backend"
[[ "$(cut -d' ' -f2 "$BACKUP_DIR/latest")" = "$sha" ]] || die "回報的雜湊和收到的不同"
echo "ok - 停止 backend 後傳出最後一份備份"

sql -d production -c "UPDATE users SET name = '新主機原本的資料'"
docker exec -d "$DB_CONTAINER" psql -U postgres -d production -c 'SELECT pg_sleep(60)'
rm "$work/actions"
touch "$work/fail-migrate"
for _ in 1 2 3 4 5; do ./take-over.sh "$sha" >/dev/null 2>&1 && die "migration 失敗時要回報失敗"; done
[[ "$(databases)" = 1 ]] || die "重試時重複更換資料庫：$(databases)"
rm "$work/fail-migrate"
touch "$work/fail-roles"
./take-over.sh "$sha" >/dev/null 2>&1 || die "監控權限失敗不應該擋住接手"
[[ "$(tail -2 "$work/actions" | tr '\n' ' ')" = "migrate roles " ]] || die "步驟順序不對"
[[ "$(sql -d production -c 'SELECT name FROM users')" = 備份裡的資料 ]] || die "沒有匯入備份"
previous="$(sql -c "SELECT datname FROM pg_database WHERE starts_with(datname, 'production_before_')")"
[[ "$(sql -d "$previous" -c 'SELECT name FROM users')" = 新主機原本的資料 ]] || die "沒有保留原本的資料庫"
echo "ok - 匯入備份並保留原本的資料庫，重試不會重複更換"

if ./take-over.sh "$(printf 'a%.0s' {1..64})" >/dev/null 2>&1; then die "找不到備份時要失敗"; fi
cp "$BACKUP_DIR"/minute/*.dump "$work/good"
head -c 500 "$work/good" >"$BACKUP_DIR/minute/99990101T000000Z.dump"
if ./take-over.sh latest >/dev/null 2>&1; then die "備份損壞時要失敗"; fi
[[ "$(sql -d production -c 'SELECT name FROM users')" = 備份裡的資料 ]] || die "失敗時不能動到現有資料庫"
echo "ok - 找不到備份或備份損壞時，不影響現有資料庫"
echo "全部通過"
