#!/usr/bin/env bash
source "$(dirname "$0")/lib.sh"

: "${BACKUP_TARGET:?例如 user@squicrates.example.ts.net}"
REMOTE_REPO="${REMOTE_REPO:-11501SoftwareEngineering-SocratesBot}"
read -ra ssh_command <<<"${BACKUP_SSH:-ssh -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new}"

if [[ "${1:-}" != --final ]] && ! is_active_host; then
	echo "backend 沒有在這台執行，不是主機，略過"
	exit 0
fi

dump="$(mktemp)"
trap 'rm -f "$dump"' EXIT
stamp="$(date -u +%Y%m%dT%H%M%SZ)"

docker exec "$DB_CONTAINER" pg_dump -U postgres -Fc "$DB_NAME" >"$dump"
docker exec -i "$DB_CONTAINER" pg_restore --list <"$dump" >/dev/null
sum="$(sha256sum "$dump" | cut -d' ' -f1)"

"${ssh_command[@]}" "$BACKUP_TARGET" "$REMOTE_REPO/devops/backup/receive.sh $stamp $sum" <"$dump"
echo "sha256=$sum"
