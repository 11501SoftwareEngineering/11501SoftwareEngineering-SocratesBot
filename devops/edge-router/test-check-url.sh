#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
work="$(mktemp -d)"
trap 'kill "$server" 2>/dev/null; wait "$server" 2>/dev/null || true; rm -rf "$work"' EXIT

python3 - "$work/port" <<'PY' &
import http.server, sys

class Handler(http.server.BaseHTTPRequestHandler):
    seen = 0

    def do_GET(self):
        Handler.seen += 1
        name = self.path[1:]
        self.send_response({"ok": 200, "slow": 200 if Handler.seen > 2 else 502, "error": 502}.get(name, 403))
        if name == "challenge":
            self.send_header("cf-mitigated", "challenge")
        self.end_headers()

    def log_message(self, *args):
        pass

server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
with open(sys.argv[1] + ".tmp", "w") as file:
    file.write(str(server.server_port))
__import__("os").rename(sys.argv[1] + ".tmp", sys.argv[1])
server.serve_forever()
PY
server=$!
for _ in $(seq 50); do [[ -s "$work/port" ]] && break; sleep 0.1; done
base="http://127.0.0.1:$(cat "$work/port")"

check() { # <name> <ok|fails> <url> <expected message>
	local actual=ok
	DELAY=0 ./check-url.sh "$3" >"$work/out" 2>"$work/err" || actual=fails
	[[ "$actual" = "$2" && ! -s "$work/out" && "$(cat "$work/err")" == *"$4"* ]] ||
		{ echo "FAILED - $1: $actual, $(cat "$work/out" "$work/err")" >&2; exit 1; }
	echo "ok - $1"
}

check "retries until the site answers" ok "$base/slow" ""
check "accepts 200" ok "$base/ok" ""
check "only warns when Cloudflare challenges the runner" ok "$base/challenge" "::warning::"
check "rejects any other 403" fails "$base/forbidden" "returned 403"
check "rejects a site that is down" fails "$base/error" "returned 502"
check "rejects a host that does not answer" fails "http://127.0.0.1:1" "returned 000"
