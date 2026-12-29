#!/usr/bin/env bash
source "$(dirname "$0")/lib.sh"

if ! traffic_is_on_a_vm; then
	target=""
	if healthy squicrates-old.tsou.me; then target=OLD_VM; fi
	if healthy squicrates-new.tsou.me; then target="${target:+both}"; target="${target:-NEW_VM}"; fi

	case "$target" in
	"") fail "兩台 VM 都沒有恢復，流量維持不變。待命的 VM 已經開機時，先到 https://squicrates-switch.tsou.me 強制切換過去，等它啟動後再執行一次" ;;
	both)
		read -rp "兩台 VM 都正常。輸入切換頁顯示的主機（OLD_VM 或 NEW_VM）：" target || true
		[[ "$target" = OLD_VM || "$target" = NEW_VM ]] || fail "沒有選擇，流量維持不變"
		;;
	esac

	request_traffic "$target"
	wait_for 120 traffic_is_on_a_vm || fail "流量還沒有回到 VM，請到 $WORKFLOW 查看結果。這台繼續提供服務"
fi

tunnel stop
stop_awake
echo "已恢復：https://$SITE_HOST 由 VM 提供服務，這台已停止對外"
echo "網站仍在本機執行，全部停止：make -C devops db-prod-down"
