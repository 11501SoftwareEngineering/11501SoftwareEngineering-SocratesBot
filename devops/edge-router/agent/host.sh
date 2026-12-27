#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

backend() { docker compose -f prod/docker-compose.backend.yml "$@"; }

case "${1:-}" in
stop)
	backend stop backend
	;;
start)
	backend up -d --no-build --wait --wait-timeout 180 backend
	docker compose -f prod/docker-compose.nginx.yml up -d --no-build
	docker exec socrates-nginx nginx -s reload 2>/dev/null || docker restart socrates-nginx >/dev/null
	;;
migrate)
	backend run --rm --no-deps -T backend uv run --frozen python scripts/run_alembic.py upgrade head
	;;
roles)
	make monitoring-db-roles
	;;
*)
	echo "用法：host.sh stop|start|migrate|roles" >&2
	exit 1
	;;
esac
