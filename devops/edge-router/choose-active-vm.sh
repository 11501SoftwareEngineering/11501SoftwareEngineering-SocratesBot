#!/usr/bin/env bash
# choose-active-vm.sh <keep | OLD_VM | NEW_VM | TEMP_VM>: print the ACTIVE_VM that a proxy deploy should use.
set -euo pipefail

fail() {
	echo "::error::$*" >&2
	exit 1
}

requested="$1"
live="$(curl -fsS --max-time 15 --retry 3 \
	-H "Authorization: Bearer ${CLOUDFLARE_API_TOKEN}" \
	"https://api.cloudflare.com/client/v4/accounts/${CLOUDFLARE_ACCOUNT_ID}/workers/scripts/squicrates-edge-proxy/settings" |
	jq -r '.result.bindings[] | select(.name == "ACTIVE_VM") | .text')"
echo "Live ACTIVE_VM: ${live}" >&2

case "$requested" in
keep)
	case "$live" in
	OLD_VM | NEW_VM | TEMP_VM) requested="$live" ;;
	*) fail "ACTIVE_VM is '${live}'. Wait for the switch to finish, then run this again." ;;
	esac
	;;
TEMP_VM) host=squicrates-temp.tsou.me ;;
OLD_VM | NEW_VM)
	[[ "$live" = TEMP_VM ]] || fail "Traffic is not on the fallback site. Use https://squicrates-switch.tsou.me to move between VMs."
	if [[ "$requested" = OLD_VM ]]; then host=squicrates-old.tsou.me; else host=squicrates-new.tsou.me; fi
	;;
*) fail "Unknown target '${requested}'" ;;
esac

if [[ -n "${host:-}" ]]; then
	curl -fsS --max-time 10 --retry 3 -o /dev/null "https://${host}/api/v1/health" || fail "${requested} is not healthy, traffic was not moved"
fi
echo "ACTIVE_VM=${requested}"
