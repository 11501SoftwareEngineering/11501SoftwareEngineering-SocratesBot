#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

work="$(mktemp -d)"
suffix="$$"
export DB_CONTAINER="backup-test-db-$suffix" COMPOSE_PROJECT="backup-test-$suffix" BACKUP_DIR="$work/backups"
backend="backup-test-backend-$suffix"
cleanup() {
	docker rm -f "$DB_CONTAINER" "$backend" >/dev/null 2>&1 || true
	rm -rf "$work"
}
trap cleanup EXIT

pass() { echo "ok - $1"; }
die() { echo "FAILED - $1" >&2; exit 1; }
rejects() {
	local name="$1" expected="$2" output
	shift 2
	if output="$("$@" 2>&1)"; then die "$name：應該失敗卻成功"; fi
	[[ "$output" == *"$expected"* ]] || die "$name：$output"
	pass "$name"
}
prints() {
	local name="$1" expected="$2" output
	shift 2
	output="$("$@")" || die "$name"
	[[ "$output" == *"$expected"* ]] || die "$name：$output"
	pass "$name"
}
start_backend() { # [oneoff]
	docker run -d --name "$backend" --label "com.docker.compose.project=$COMPOSE_PROJECT" \
		--label "com.docker.compose.oneoff=${1:-False}" \
		--label com.docker.compose.service=backend --entrypoint sleep postgres:18-alpine 600 >/dev/null
}
stop_backend() { docker rm -f "$backend" >/dev/null; }
sql() { docker exec -i "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -qAt "$@"; }
sha() { sha256sum "$1" | cut -d' ' -f1; }
count() { find "$BACKUP_DIR/$1" -name '*.dump' | wc -l | tr -d ' '; }

docker run -d --name "$DB_CONTAINER" -e POSTGRES_PASSWORD=test -e POSTGRES_DB=production postgres:18-alpine >/dev/null
for _ in $(seq 60); do sql -h 127.0.0.1 -d production -c 'SELECT 1' >/dev/null 2>&1 && break; sleep 0.5; done
sql -d production <<'SQL'
CREATE ROLE grafana_ro;
CREATE TABLE alembic_version (version_num text);
INSERT INTO alembic_version VALUES ('abc123');
CREATE TABLE users (id int PRIMARY KEY, name text);
INSERT INTO users SELECT n, '使用者' || n FROM generate_series(1, 500) n;
GRANT SELECT ON users TO grafana_ro;
SQL

cat >"$work/ssh" <<'SH'
#!/usr/bin/env bash
[[ "$1" = other@vm ]] || exit 9
COMPOSE_PROJECT=other bash -c "$2"
SH
chmod +x "$work/ssh"
mkdir -p "$work/repo/devops"
ln -s "$PWD" "$work/repo/devops/backup"
export BACKUP_SSH="$work/ssh" BACKUP_TARGET=other@vm REMOTE_REPO="$work/repo"

prints "待命機不傳送備份" 略過 ./send.sh

start_backend True
prints "執行 migration 的臨時容器不算主機" 略過 ./send.sh
stop_backend

start_backend
prints "主機傳送備份，待命機收到" 已接收 ./send.sh
[[ "$(count minute)/$(count hourly)/$(count daily)" = 1/1/1 ]] || die "份數不對"
good=("$BACKUP_DIR"/minute/*.dump)

rejects "主機不接受備份" "是主機" ./receive.sh 20260101T000000Z "$(sha "${good[0]}")" <"${good[0]}"
BACKUP_SSH=false ./send.sh >/dev/null 2>&1 && die "連不到待命機時應該失敗"
pass "連不到待命機時回報失敗"
DOCKER_HOST=unix:///nonexistent rejects "查不到 Docker 狀態時拒絕接收" "無法查詢 Docker" \
	./receive.sh 20260101T000000Z "$(sha "${good[0]}")" <"${good[0]}"
stop_backend

head -c 1000 "${good[0]}" >"$work/cut"
rejects "傳到一半的備份被丟棄" "sha256 不符" ./receive.sh 20260101T000000Z "$(sha "${good[0]}")" <"$work/cut"
rejects "擋下不合法的時間" "時間格式不對" ./receive.sh '../../x' "$(sha "${good[0]}")" <"${good[0]}"
[[ "$(count minute)" = 1 ]] && [[ -z "$(find "$BACKUP_DIR" -name '.incoming*')" ]] || die "失敗後留下多餘檔案"
pass "失敗時不影響既有備份，也不留暫存檔"

prints "還原到新資料庫" "使用者 500 筆" ./restore.sh "${good[0]}" restored
[[ "$(sql -d restored -c 'SELECT name FROM users WHERE id = 7')" = 使用者7 ]] || die "還原內容不對"
rejects "不覆寫現有資料庫" "已經存在" ./restore.sh "${good[0]}" production
prints "還原測試成功" 還原成功 ./restore.sh --check
[[ -z "$(sql -c "SELECT 1 FROM pg_database WHERE datname = 'restore_check'")" ]] || die "沒有清掉測試資料庫"
pass "還原測試後清理"
touch -t 202601010000 "${good[0]}"
rejects "備份太舊時回報失敗" "超過 5 分鐘" ./restore.sh --check
cp "$work/cut" "$BACKUP_DIR/minute/99990101T000000Z.dump"
rejects "損壞的備份無法通過還原測試" "" ./restore.sh --check
rm "$BACKUP_DIR/minute/99990101T000000Z.dump"

latest="$(cat "$BACKUP_DIR/latest")"
./receive.sh 20260101T000000Z "$(sha "$work/cut")" <"$work/cut" >/dev/null
[[ "$(cat "$BACKUP_DIR/latest")" = "$latest" ]] || die "較早的備份蓋掉了最新的紀錄"
pass "較晚傳完的舊備份不會蓋掉最新的紀錄"

rm -rf "$BACKUP_DIR"
sum="$(sha "$work/cut")"
for day in 01 02 03 04 05 06 07 08 09; do
	for minute in $(seq -w 0 7); do
		./receive.sh "202601${day}T0${minute:0:1}0${minute}00Z" "$sum" <"$work/cut" >/dev/null
	done
done
[[ "$(count minute)/$(count hourly)/$(count daily)" = 60/24/7 ]] || die "保留份數不對：$(count minute)/$(count hourly)/$(count daily)"
[[ -e "$BACKUP_DIR/daily/20260109.dump" ]] && [[ ! -e "$BACKUP_DIR/daily/20260102.dump" ]] || die "應該留下最新的備份"
pass "保留 60 份每分鐘、24 份每小時、7 份每日"
[[ "$(find "$BACKUP_DIR" -type f -perm -004 | wc -l | tr -d ' ')" = 0 ]] || die "其他使用者讀得到備份"
pass "只有擁有者讀得到備份"
echo "全部通過"
