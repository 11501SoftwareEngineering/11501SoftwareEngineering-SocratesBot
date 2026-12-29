# shellcheck shell=bash
# Sourced by test.sh.
echo OLD_VM >"$LIVE"

name="tunnel creates the tunnel and DNS, and prints the token"
run ok tunnel "" "" eyJtoken
logged "tunnels create"
logged "dns records create"
pass

name="tunnel can run again"
EXISTING=1 run ok tunnel "" "" eyJtoken
not_logged "tunnels create"
not_logged "dns records create"
pass

name="tunnel does not take over a DNS record that points elsewhere"
EXISTING=1 DNS=other.example run fails tunnel "" "" other.example
pass

name="on refuses a VM that the switch page manages"
touch "$devops/prod/agent.env"
run fails on "$TEMP" y "切換頁"
rm "$devops/prod/agent.env"
pass

name="on rejects a malformed tunnel token"
run fails on "$TEMP" $'wrong\n' "格式不對"
[[ ! -f "$runtime/tunnel.env" ]] || die "saved it"
pass

name="on does not reuse development settings"
echo APP_ENV=development >"$work/backend/.env"
run fails on "$TEMP" $'eyJtoken\n' "開發用"
not_logged "^make"
rm "$work/backend/.env"
pass

name="on stops when make deploy fails"
MAKE_FAILS=1 run fails on "$TEMP" $'ai-key\ny\n' ""
live OLD_VM
not_logged "gh workflow"
pass

name="on prepares, deploys and creates accounts without a backup"
rm "$work/backend/.env" "$devops/prod"/*
run ok on "$TEMP" $'ai-key\nn\n' "沒有更改流量"
logged "make -C .* deploy"
logged "python -"
not_logged "take-over.sh"
not_logged "^cf"
grep -q '^OPENAI_API_KEY=ai-key$' "$work/backend/.env" || die "key"
grep -q "^POSTGRES_PASSWORD=$(cat "$devops/prod/db_default_user_password.txt")$" "$work/backend/.env" || die "passwords differ"
[[ "$(cat "$work/out")" != *ai-key* && "$(cat "$work/out")" != *eyJ* ]] || die "printed a secret"
cmp -s "$runtime/accounts.txt" "$LIVE.accounts" || die "created other accounts than it saved"
[[ "$(grep -cE '^(teacher|student-[1-5]) [0-9a-f]{16}$' "$runtime/accounts.txt")" = 6 ]] || die "accounts"
! grep -qFf <(cut -d' ' -f2 "$runtime/accounts.txt") "$work/out" || die "printed a password"
[[ "$(find "$runtime" "$work/backend" "$devops/prod" -type f -perm -004)" = "$work/backend/config.yaml" ]] || die "wrong files are readable by others"
pass

name="on keeps the settings and does not deploy a running site again"
before="$(cat "$work/backend/.env" "$devops/prod"/*)"
run ok on "$TEMP" $'n\n' "沒有更改流量"
not_logged "^make"
[[ "$(cat "$work/backend/.env" "$devops/prod"/*)" = "$before" ]] || die "settings changed"
pass

name="on keeps the existing accounts"
USERS=3 run ok on "$TEMP" $'n\n' "沒有更改流量"
not_logged "python -"
pass

name="on loads the newest backup of this computer"
mkdir -p "$BACKUP_DIR"
echo "20261227T120000Z abc" >"$BACKUP_DIR/latest"
run ok on "$TEMP" $'n\n' "匯入備份 20261227T120000Z"
[[ "$(grep -E 'host|take' "$LOG" | tr '\n' '|')" = "host.sh stop|take-over.sh abc|host.sh start|" ]] || die "order"
not_logged "python -"
pass

name="on does not load the same backup twice"
LOADED=abc run ok on "$TEMP" $'n\n' "已經在使用"
not_logged "host.sh"
pass

name="on loads the backup file that was given"
echo dump >"$work/my.dump"
sum="$(sha256sum "$work/my.dump" | cut -d' ' -f1)"
BACKUP="$work/my.dump" run ok on "$TEMP" $'n\n' "my.dump"
logged "take-over.sh $sum"
[[ "$(cat "$BACKUP_DIR/latest")" == *" $sum" ]] || die "not the newest backup"
pass

name="on rejects a missing backup file before it stops anything"
BACKUP=missing.dump run fails on "$TEMP" $'y\n' "絕對路徑"
not_logged "host.sh"
pass

name="on starts the site again and forgets a backup that cannot be loaded"
echo broken >"$work/broken.dump"
BROKEN=take-over.sh BACKUP="$work/broken.dump" run fails on "$TEMP" $'y\n' "匯入失敗"
logged "host.sh start"
live OLD_VM
[[ "$(cat "$BACKUP_DIR/latest")" == *" $sum" ]] || die "newest backup changed"
! grep -rq broken "$BACKUP_DIR" || die "kept the broken backup"
pass
rm -r "$BACKUP_DIR"
export USERS=3

name="on keeps the traffic when the tunnel does not answer"
run fails on "" $'y\n' "沒有回應"
live OLD_VM
pass

for input in "" $'\n'; do
	name="on asks before moving traffic (answer: $(printf '%q' "$input"))"
	run ok on "$TEMP" "$input" "沒有更改流量"
	not_logged "gh workflow"
	pass
done

name="on reports traffic that did not move"
DEPLOY_FAILS=1 run fails on "$TEMP" $'y\n' "流量還沒有改變"
pass

name="on explains what to click without the GitHub CLI"
NO_GH=1 run fails on "$TEMP" $'y\n' "active_vm 選 TEMP_VM"
pass

name="on warns when a VM still works"
run ok on "$TEMP $NEW" $'n\n' "$NEW 仍正常運作"
pass

name="on moves the traffic after a yes"
run ok on "$TEMP" $'y\n' "確認自動切換是「關閉」"
[[ "$(cat "$work/out")" == *已上線* ]] || die "output"
live TEMP_VM
pass

name="on leaves the data alone once the traffic is here"
BACKUP="$work/my.dump" run ok on "$TEMP" $'y\n' "流量已經在這台"
not_logged "host.sh"
pass

name="off keeps the traffic while both VMs are down"
run fails off "$TEMP" "" "兩台 VM 都沒有恢復"
live TEMP_VM
not_logged " stop"
pass

name="off needs a choice when both VMs work"
run fails off "$TEMP $OLD $NEW" $'\n' "沒有選擇"
live TEMP_VM
pass

name="off keeps serving when the traffic does not move"
DEPLOY_FAILS=1 run fails off "$TEMP $NEW" "" "這台繼續提供服務"
not_logged " stop"
pass

name="off returns to the only VM that works"
run ok off "$TEMP $NEW" "" "已恢復"
live NEW_VM
logged " stop"
pass

name="off uses the VM that was typed"
echo TEMP_VM >"$LIVE"
run ok off "$TEMP $OLD $NEW" $'OLD_VM\n' "已恢復"
live OLD_VM
pass

name="off only disconnects when the traffic is already back"
run ok off "$TEMP $OLD" "" "已恢復"
not_logged "gh workflow"
logged " stop"
pass
