#!/usr/bin/env bash
# OWASP ZAP baseline (passive) scan of a disposable copy of the site.
#
# Usage: bash scripts/zap-baseline.sh [report-dir]
#
# Builds both images and serves them with devops/prod/nginx.conf. Everything
# runs on an internal Docker network where squicrates.ntnu.cc is an alias of
# that nginx, so ZAP cannot reach the real site or any existing container.
set -euo pipefail

ZAP_IMAGE="ghcr.io/zaproxy/zaproxy:2.17.1@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c"
SITE=squicrates.ntnu.cc

cd "$(dirname "$0")/.."
report="${1:-zap-report}"
mkdir -p "$report"
report="$(cd "$report" && pwd)"
chmod 777 "$report" # ZAP runs as its own user
run="zap-$$"
work="$(mktemp -d)"

cleanup() {
  docker rm -f -v "$run-nginx" "$run-backend" "$run-db" "$run-redis" "$run-dist" >/dev/null 2>&1 || true
  docker network rm "$run" >/dev/null 2>&1 || true
  docker rmi "$run-backend" "$run-frontend" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT

docker build -q -t "$run-backend" backend &
backend_build=$!
docker build -q -t "$run-frontend" --build-arg "VITE_API_BASE_URL=http://$SITE" frontend
wait "$backend_build"

docker create --name "$run-dist" "$run-frontend" >/dev/null
docker cp -q "$run-dist:/app/dist" "$work/dist"
chmod -R a+rX "$work"

docker network create --internal "$run" >/dev/null
docker run -d --name "$run-db" --network "$run" --network-alias db \
  -e POSTGRES_PASSWORD=postgres postgres:18-alpine >/dev/null
docker run -d --name "$run-redis" --network "$run" --network-alias redis \
  redis:8-alpine >/dev/null
for _ in $(seq 30); do
  # -h: the server only listens on TCP once first-run setup is finished.
  docker exec "$run-db" pg_isready -q -h 127.0.0.1 -U postgres && break
  sleep 1
done

docker run -d --name "$run-backend" --network "$run" --network-alias socrates-backend \
  -e APP_ENV=development -e APP_NAME=zap -e APP_HOST=0.0.0.0 -e APP_PORT=8000 \
  -e CORS_ORIGINS="[\"http://$SITE\"]" \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=postgres \
  -e POSTGRES_HOST=db -e POSTGRES_PORT=5432 -e REDIS_HOST=redis -e REDIS_PORT=6379 \
  -e JWT_SECRET_KEY=zap-only-jwt-secret-key-not-for-production \
  -e TEACHER_API_KEY_SECRET=zap-only-teacher-secret-not-for-production \
  -e JWT_ALGORITHM=HS256 -e ACCESS_TOKEN_EXPIRE_MINUTES=15 \
  -e OPENAI_API_KEY= -e ANTHROPIC_API_KEY= \
  "$run-backend" >/dev/null

# nginx.conf may include sibling *.conf files.
mounts=()
for conf in devops/prod/*.conf; do
  mounts+=(-v "$PWD/$conf:/etc/nginx/$(basename "$conf"):ro")
done
docker run -d --name "$run-nginx" --network "$run" --network-alias "$SITE" \
  "${mounts[@]}" -v "$work/dist:/usr/share/nginx/html:ro" nginx:alpine >/dev/null

ready=
for _ in $(seq 60); do
  if docker exec "$run-nginx" wget -q -T 3 -O /dev/null "http://$SITE/api/v1/health"; then
    ready=1
    break
  fi
  [ "$(docker inspect -f '{{.State.Running}}' "$run-backend")" = true ] || break
  sleep 1
done 2>/dev/null
if [ -z "$ready" ]; then
  echo "The site did not start" >&2
  docker logs --tail 50 "$run-backend" >&2
  docker logs --tail 20 "$run-nginx" >&2
  exit 1
fi

# -I: warnings do not fail the scan. -j: the SPA needs a browser to crawl.
docker run --rm --network "$run" -v "$report:/zap/wrk" "$ZAP_IMAGE" \
  zap-baseline.py -t "http://$SITE/" -I -j -m 2 -z "-silent" \
  -r report.html -J report.json -w report.md
