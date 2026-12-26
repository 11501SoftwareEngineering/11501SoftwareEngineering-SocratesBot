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
[[ "$(cat "$work/actions")" = stop ]] || die "drain must stop the backend first"
[[ "$(cut -d' ' -f2 "$BACKUP_DIR/latest")" = "$sha" ]] || die "the reported hash differs from the received one"
echo "ok - stops the backend, then sends the final backup"

sql -d production -c "UPDATE users SET name = '新主機原本的資料'"
docker exec -d "$DB_CONTAINER" psql -U postgres -d production -c 'SELECT pg_sleep(60)'
rm "$work/actions"
touch "$work/fail-migrate"
for _ in 1 2 3 4 5; do ./take-over.sh "$sha" >/dev/null 2>&1 && die "a failed migration must be reported"; done
[[ "$(databases)" = 1 ]] || die "retries replaced the database more than once: $(databases)"
rm "$work/fail-migrate"
touch "$work/fail-roles"
./take-over.sh "$sha" >/dev/null 2>&1 || die "failed monitoring grants must not block the takeover"
[[ "$(tail -2 "$work/actions" | tr '\n' ' ')" = "migrate roles " ]] || die "wrong step order"
[[ "$(sql -d production -c 'SELECT name FROM users')" = 備份裡的資料 ]] || die "the backup was not restored"
previous="$(sql -c "SELECT datname FROM pg_database WHERE starts_with(datname, 'production_before_')")"
[[ "$(sql -d "$previous" -c 'SELECT name FROM users')" = 新主機原本的資料 ]] || die "the previous database was not kept"
echo "ok - restores the backup, keeps the previous database, and replaces it only once across retries"

sql -d production -c "UPDATE users SET name = '切換前自己的資料'"
rm "$work/actions"
./take-over.sh own >/dev/null 2>&1 || die "taking over with its own database must not fail"
[[ "$(sql -d production -c 'SELECT name FROM users')" = 切換前自己的資料 ]] || die "own must not replace the database"
[[ "$(tr '\n' ' ' <"$work/actions")" = "migrate roles " ]] || die "own must also run migrations and grants"
sql -d production -c "UPDATE users SET name = '備份裡的資料'"
echo "ok - takes over with its own database"

if ./take-over.sh "$(printf 'a%.0s' {1..64})" >/dev/null 2>&1; then die "a missing backup must fail"; fi
cp "$BACKUP_DIR"/minute/*.dump "$work/good"
head -c 500 "$work/good" >"$BACKUP_DIR/minute/99990101T000000Z.dump"
if ./take-over.sh latest >/dev/null 2>&1; then die "a damaged backup must fail"; fi
[[ "$(sql -d production -c 'SELECT name FROM users')" = 備份裡的資料 ]] || die "a failure must not touch the current database"
echo "ok - a missing or damaged backup leaves the current database alone"
echo "all passed"
