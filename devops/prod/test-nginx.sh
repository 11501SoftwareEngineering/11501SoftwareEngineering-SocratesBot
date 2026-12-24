#!/bin/sh
# Exercise the production config without publishing ports or using a live backend.
set -eu
cd "$(dirname "$0")"
docker run --rm -i --network none --add-host socrates-backend:127.0.0.1 \
  -v "$PWD/nginx.conf:/etc/nginx/nginx.conf:ro" \
  -v "$PWD/security_headers.conf:/etc/nginx/security_headers.conf:ro" \
  nginx:alpine sh -eu <<'CONTAINER'
cd /usr/share/nginx/html
mkdir -p assets
echo 'test' > index.html
echo 'static' > favicon.svg
echo '{}' > version.json
echo 'export {}' > assets/test.js
nginx -t
# The production syslog destination is intentionally unreachable here.
nginx > /tmp/access.log 2>/tmp/error.log || { cat /tmp/error.log; exit 1; }

host=squicrates.ntnu.cc
request() {
  path=$1
  expected=$2
  shift 2
  status=$(curl -sS --max-time 5 -o /tmp/body -D /tmp/raw -w '%{http_code}' \
    -H "Host: $host" "$@" "http://127.0.0.1$path")
  tr -d '\r' < /tmp/raw > /tmp/headers
  echo "$status $path"
  [ "$status" = "$expected" ] || { cat /tmp/headers; exit 1; }
}

header() {
  actual=$(grep -i "^$1:" /tmp/headers || true)
  [ "$actual" = "$1: $2" ] || {
    echo "Expected $1: $2, got '$actual' on $path" >&2
    exit 1
  }
}

https_request() {
  request "$@" -H 'X-Forwarded-Proto: https'
  header X-Frame-Options SAMEORIGIN
  header X-Content-Type-Options nosniff
  header Referrer-Policy strict-origin-when-cross-origin
  header Cross-Origin-Opener-Policy same-origin
  header Cross-Origin-Resource-Policy same-origin
  header Cross-Origin-Embedder-Policy require-corp
  header Permissions-Policy 'camera=(), microphone=(self), geolocation=()'
  header Strict-Transport-Security 'max-age=31536000; includeSubDomains'
}

for page in / /index.html /announcements /login /login/ /register /forbidden \
    /admin /admin/users /teacher /teacher/courses /student /student/courses \
    /student/courses/123/topics/456; do
  https_request "$page" 200
  header Cache-Control no-cache
  cmp index.html /tmp/body
done
# Unknown URLs must render the same SPA shell without claiming the path exists.
for page in /cgi-bin/formnow.cgi /WEB-INF/lib/ /foo /ws/test /student-extra /login/unknown; do
  https_request "$page" 404
  header Cache-Control no-cache
  cmp index.html /tmp/body
done
https_request /foo 404 -I
https_request /favicon.svg 200
cmp favicon.svg /tmp/body
https_request /assets/missing.js 404
if cmp -s index.html /tmp/body; then
  echo 'Missing assets must not return the SPA shell' >&2
  exit 1
fi
https_request /version.json 200 -I
header Cache-Control no-store
https_request /assets/test.js 200 -I
grep -Fxq 'Cache-Control: max-age=31536000' /tmp/headers
grep -Fxq 'Cache-Control: public, immutable' /tmp/headers
https_request /grafana 301 -I
header Location /grafana/
https_request /metrics 404 -I
# Expect nginx to reject the request before contacting the absent upstream.
for route in /api/test /api/v1/auth/login /api/v1/sessions/test/messages/stream; do
  https_request "$route" 413 -X POST -H 'Content-Length: 1048577'
done
host=squicrates.ssr.ntnu.cc
request / 200 -I
if grep -qi '^Strict-Transport-Security:' /tmp/headers; then
  echo 'Unexpected HSTS on plain HTTP' >&2
  exit 1
fi

# A 444 closes the connection without an HTTP response (curl exit code 52).
code=0
curl -s -H 'Host: unknown.invalid' --max-time 5 http://127.0.0.1/ -o /dev/null || code=$?
[ "$code" = 52 ] || { echo "Unexpected curl exit code for unknown Host: $code"; exit 1; }
echo 'nginx checks passed'
CONTAINER
