#!/usr/bin/env bash
# on.sh: run the site on this computer and connect it to the public address. BACKUP=<file> picks a backup.
source "$(dirname "$0")/lib.sh"

[[ ! -f "$here/../prod/agent.env" ]] || fail "這台由切換頁管理，請用 https://squicrates-switch.tsou.me"
docker info >/dev/null 2>&1 || fail "Docker 沒有啟動"
[[ -z "${BACKUP:-}" || -f "$BACKUP" ]] || fail "找不到備份 ${BACKUP}，請用絕對路徑"
if site_runs && traffic_is_here; then
	echo "流量已經在這台電腦"
	exit 0
fi

mkdir -p "$runtime"
if [[ ! -f "$runtime/tunnel.env" ]]; then
	token=""
	read -rsp "tunnel token（向 tsou.me 的擁有者索取）：" token || true
	echo
	[[ "$token" =~ ^eyJ[A-Za-z0-9+/=_-]+$ ]] || fail "tunnel token 格式不對"
	echo "TUNNEL_TOKEN=$token" >"$runtime/tunnel.env"
fi

for host in squicrates-old.tsou.me squicrates-new.tsou.me; do
	if healthy "$host"; then
		echo "[warn] $host 仍正常運作，切換頁可以保留全部資料：https://squicrates-switch.tsou.me" >&2
	fi
done

if ! site_runs; then
	"$here/prepare.sh"
	make -C "$here/.." deploy
fi
"$here/restore.sh" "${BACKUP:-}"
tunnel up -d
wait_for 20 healthy "$TEMP_HOST" || fail "https://$TEMP_HOST 沒有回應。查看：docker compose -p squicrates-temp logs"

echo "先到 https://squicrates-switch.tsou.me 確認自動切換是「關閉」，而且沒有進行中的切換"
answer=""
read -rp "網站正常。把 https://$SITE_HOST 指到這台電腦？[y/N] " answer || true
if [[ "$answer" != [yY] ]]; then
	tunnel stop
	echo "沒有更改流量"
	exit 0
fi

stop_awake
if command -v caffeinate >/dev/null; then
	nohup caffeinate -is >/dev/null 2>&1 &
	echo $! >"$runtime/caffeinate.pid"
fi
request_traffic TEMP_VM
wait_for 120 traffic_is_here || fail "流量還沒有改變，請到 $WORKFLOW 查看結果。這台仍在執行"

echo "已上線：https://$SITE_HOST"
echo "請接上電源，不要闔上螢幕。VM 恢復後執行 make -C devops temp-off"
