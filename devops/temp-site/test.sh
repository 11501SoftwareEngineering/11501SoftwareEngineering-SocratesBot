#!/usr/bin/env bash
set -euo pipefail

source_dir="$(cd "$(dirname "$0")" && pwd)"
shell="${TEST_SHELL:-bash}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
devops="$work/devops"
site="$devops/temp-site"
runtime="$site/runtime"
mkdir -p "$work/bin" "$work/backend" "$site" "$devops/prod" "$devops/backup" "$devops/edge-router/agent"
cp "$source_dir"/{docker-compose.yml,accounts.py,*.sh} "$site/"
cp "$source_dir/../backup/lib.sh" "$devops/backup/"

for script in edge-router/agent/host.sh edge-router/agent/take-over.sh; do
	cat >"$devops/$script" <<'SH'
#!/usr/bin/env bash
echo "$(basename "$0") $*" >>"$LOG"
[[ "$(basename "$0")" != "${BROKEN:-}" ]]
SH
done
cat >"$work/bin/docker" <<'SH'
#!/usr/bin/env bash
echo "docker $*" >>"$LOG"
case "$*" in
*wget*) [[ -f "$DEPLOYED" ]] ;;
logs*) if [[ "$(cat "$LIVE")" = TEMP_VM ]]; then cat "$LIVE.request"; fi ;;
*shobj_description*) echo "${LOADED:-}" ;;
*"count(*)"*) echo "${USERS:-0}" ;;
*"python -"*) cat >"$LIVE.accounts" ;;
esac
SH
printf '#!/bin/sh\n' >"$work/bin/caffeinate"
cat >"$work/bin/make" <<'SH'
#!/usr/bin/env bash
echo "make $*" >>"$LOG"
[[ -n "${MAKE_FAILS:-}" ]] && exit 1
touch "$DEPLOYED"
SH
# Stands in for the GitHub workflow.
cat >"$work/bin/gh" <<'SH'
#!/usr/bin/env bash
echo "gh $*" >>"$LOG"
[[ -z "${NO_GH:-}" ]] || exit 1
if [[ "$1" = workflow && -z "${DEPLOY_FAILS:-}" ]]; then echo "${*##*active_vm=}" | awk '{print $NF}' >"$LIVE"; fi
SH
# UP lists the hosts that answer; $LIVE holds the current ACTIVE_VM.
cat >"$work/bin/curl" <<'SH'
#!/usr/bin/env bash
host="${!#}"
host="${host#https://}"
host="${host%%/*}"
echo "${!#}" >"$LIVE.request"
if [[ "$host" = squicrates.ntnu.cc || " $UP " == *" $host "* ]]; then printf 200; else printf 530; fi
SH
cat >"$work/bin/cf" <<'SH'
#!/usr/bin/env bash
echo "cf $*" >>"$LOG"
id=11111111-2222-3333-4444-555555555555
case "$*" in
"tunnels list"*) if [[ -n "${EXISTING:-}" ]]; then echo "[{\"name\":\"squicrates-temp\",\"id\":\"$id\"}]"; else echo '[]'; fi ;;
"tunnels create"*) echo "{\"id\":\"$id\"}" ;;
"tunnels token get"*) echo '"eyJtoken"' ;;
"dns records list"*) if [[ -n "${EXISTING:-}" ]]; then echo "[{\"content\":\"${DNS:-$id.cfargotunnel.com}\"}]"; else echo '[]'; fi ;;
*) echo '{}' ;;
esac
SH
chmod +x "$work/bin"/* "$devops"/*/*.sh "$devops"/edge-router/agent/*.sh
export PATH="$work/bin:$PATH" DELAY=0 TRIES=2 PORTS="" DEPLOYED="$work/deployed" LOG="$work/log" LIVE="$work/live" BACKUP_DIR="$work/backups"
OLD=squicrates-old.tsou.me NEW=squicrates-new.tsou.me TEMP=squicrates-temp.tsou.me

die() {
	echo "FAILED - $name: $1" >&2
	cat "$work/out" "$LOG" >&2
	exit 1
}
run() { # <ok|fails> <script> <hosts that are up> <typed input> <expected output>
	local actual=ok
	: >"$LOG"
	printf '%s' "$4" | UP="$3" "$shell" "$site/$2.sh" >"$work/out" 2>&1 || actual=fails
	[[ "$actual" = "$1" ]] || die "$actual"
	[[ "$(cat "$work/out")" == *"$5"* ]] || die "output"
}
live() { [[ "$(cat "$LIVE")" = "$1" ]] || die "traffic goes to $(cat "$LIVE")"; }
logged() { grep -q -- "$1" "$LOG" || die "missing $1"; }
not_logged() { ! grep -q -- "$1" "$LOG" || die "unexpected $1"; }
pass() { echo "ok - $name"; }

source "$source_dir/test-cases.sh"
