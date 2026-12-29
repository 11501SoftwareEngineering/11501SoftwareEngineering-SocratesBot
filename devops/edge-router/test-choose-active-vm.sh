#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cat >"$work/curl" <<'SH'
#!/usr/bin/env bash
case "${!#}" in
*api.cloudflare.com*) [[ "$LIVE" != error ]] && echo "{\"result\":{\"bindings\":[{\"name\":\"ACTIVE_VM\",\"text\":\"$LIVE\"}]}}" ;;
*) if [[ " $UP " == *" ${!#} "* ]]; then echo status=200; else echo status=502; fi ;;
esac
SH
chmod +x "$work/curl"

check() { # <name> <live value> <healthy host> <requested> <expected value, empty when it must fail>
	local actual
	actual="$(PATH="$work:$PATH" LIVE="$2" UP="https://$3/api/v1/health" CLOUDFLARE_API_TOKEN=x CLOUDFLARE_ACCOUNT_ID=y DELAY=0 \
		./choose-active-vm.sh "$4" 2>/dev/null)" || actual=""
	[[ "$actual" = "${5:+ACTIVE_VM=$5}" ]] || { echo "FAILED - $1: got '$actual'" >&2; exit 1; }
	echo "ok - $1"
}
TEMP=squicrates-temp.tsou.me NEW=squicrates-new.tsou.me

check "keeps the live VM" NEW_VM "" keep NEW_VM
check "keeps the fallback site" TEMP_VM "" keep TEMP_VM
check "does not deploy during a switch" MAINTENANCE "" keep ""
check "does not deploy when the live value cannot be read" error "$TEMP" TEMP_VM ""
check "moves to a healthy fallback site" OLD_VM "$TEMP" TEMP_VM TEMP_VM
check "moves to the fallback site when a switch is stuck" MAINTENANCE "$TEMP" TEMP_VM TEMP_VM
check "does not move to a fallback site that is down" OLD_VM "" TEMP_VM ""
check "returns to a healthy VM" TEMP_VM "$NEW" NEW_VM NEW_VM
check "does not return to a VM that is down" TEMP_VM "$NEW" OLD_VM ""
check "does not replace the switch page" OLD_VM "$NEW" NEW_VM ""
check "rejects an unknown target" OLD_VM "$TEMP" typo ""
