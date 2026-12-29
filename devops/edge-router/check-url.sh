#!/usr/bin/env bash
# check-url.sh <url>: fail unless the URL returns 200. Bot Fight Mode challenges GitHub runners and
# no Cloudflare rule can exempt them, so a challenge is only a warning. Prints to stderr.
set -euo pipefail

status=000
for attempt in 1 2 3 4 5; do
	[[ "$attempt" = 1 ]] || sleep "${DELAY:-3}"
	response="$(curl -sS --max-time 10 -o /dev/null -D - -w 'status=%{http_code}' "$1" | tr -d '\r')" || true
	status="${response##*status=}"
	[[ "$status" != 200 ]] || exit 0
	if grep -qix 'cf-mitigated: challenge' <<<"$response"; then
		echo "::warning::Cloudflare challenged this runner, so $1 was not checked. Open it in a browser." >&2
		exit 0
	fi
done
echo "::error::$1 returned ${status}" >&2
exit 1
