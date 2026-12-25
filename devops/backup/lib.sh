# shellcheck shell=bash
set -euo pipefail
umask 077

DB_CONTAINER="${DB_CONTAINER:-squicrates-postgres-prod}"
DB_NAME="${DB_NAME:-production}"
BACKUP_DIR="${BACKUP_DIR:-$HOME/db-backups}"

fail() {
	echo "[error] $*" >&2
	exit 1
}

is_active_host() {
	local ids
	ids="$(docker ps -q \
		--filter "label=com.docker.compose.project=${COMPOSE_PROJECT:-prod}" \
		--filter label=com.docker.compose.oneoff=False \
		--filter label=com.docker.compose.service=backend)" || fail "無法查詢 Docker"
	[[ -n "$ids" ]]
}
