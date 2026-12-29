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
revisions)
	backend run --rm --no-deps -T backend uv run --frozen python - <<'PY'
from alembic.config import Config
from alembic.script import ScriptDirectory

import app.core.config  # noqa: F401
import app.core.alembic_utf8  # noqa: F401

for script in ScriptDirectory.from_config(Config("alembic.ini")).walk_revisions():
    print(f"revision={script.revision}")
PY
	;;
upgrade-copy)
	backend run --rm --no-deps -T -e POSTGRES_DB="$2" backend uv run --frozen python scripts/run_alembic.py upgrade head
	;;
downgrade-copy)
	backend run --rm --no-deps -T -e POSTGRES_DB="$2" backend uv run --frozen python scripts/run_alembic.py downgrade "$3"
	;;
roles)
	make monitoring-db-roles
	;;
*)
	echo "用法：host.sh stop|start|migrate|roles|revisions|upgrade-copy <db>|downgrade-copy <db> <revision>" >&2
	exit 1
	;;
esac
