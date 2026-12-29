#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

"${HOST_CTL:-./host.sh}" stop
if [[ -n "${1:-}" ]]; then
	export HANDOVER_DB=production_handover
	trap './copy.sh drop "$HANDOVER_DB"' EXIT
	./copy.sh downgraded "$HANDOVER_DB" "$1"
	DB_NAME="$HANDOVER_DB" ../../backup/send.sh --final
else
	../../backup/send.sh --final
fi
