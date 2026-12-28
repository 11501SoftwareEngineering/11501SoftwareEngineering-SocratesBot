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
[[ ! -e "$work/fail-\$1" ]] || exit 1
db() { docker exec -i "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -q -d "\$1"; }
case "\$1" in
upgrade-copy) db "\$2" <<<"ALTER TABLE users RENAME name TO title; UPDATE alembic_version SET version_num = 'new456'" ;;
downgrade-copy) db "\$2" <<<"ALTER TABLE users RENAME title TO name; UPDATE alembic_version SET version_num = '\$3'" ;;
esac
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
rm "$BACKUP_DIR/minute/99990101T000000Z.dump"

copies() { sql -c "SELECT count(*) FROM pg_database WHERE datname IN ('production_rehearsal', 'production_handover')"; }
[[ "$(./copy.sh backup-revision)" = abc123 ]] || die "wrong revision read from the backup"
./copy.sh rehearse-upgrade latest >/dev/null 2>&1 || die "the upgrade rehearsal failed"
[[ "$(sql -d production_rehearsal -c 'SELECT title FROM users')" = 備份裡的資料 ]] || die "the copy was not upgraded"
./copy.sh rehearse-downgrade abc123 >/dev/null 2>&1 || die "the downgrade rehearsal failed"
[[ "$(sql -d production -c 'SELECT version_num FROM alembic_version')" = abc123 ]] || die "a rehearsal changed the live database"
[[ "$(copies)" = 0 ]] || die "the rehearsal left its copy behind"
echo "ok - rehearses migrations both ways on a copy"

"$HOST_CTL" upgrade-copy production
sql -d production -c "UPDATE users SET title = '新版寫入的資料'"
sleep 1
touch "$work/fail-downgrade-copy"
if ./drain.sh abc123 >/dev/null 2>&1; then die "a failed downgrade must be reported"; fi
[[ "$(copies)" = 0 ]] || die "a failed downgrade left its copy behind"
rm "$work/fail-downgrade-copy"
output="$(./drain.sh abc123 2>/dev/null)"
[[ "$(sql -d production -c 'SELECT title FROM users')" = 新版寫入的資料 ]] || die "handing over changed the live database"
[[ "$(copies)" = 0 ]] || die "the handover left its copy behind"
./take-over.sh "${output##*sha256=}" >/dev/null 2>&1 || die "the older code could not take over"
[[ "$(sql -d production -c 'SELECT name FROM users')" = 新版寫入的資料 ]] || die "data written by the newer code was lost"
[[ "$(sql -d production -c 'SELECT version_num FROM alembic_version')" = abc123 ]] || die "the older code received a newer database"
echo "ok - hands a downgraded copy to older code and keeps new data"
echo "all passed"
