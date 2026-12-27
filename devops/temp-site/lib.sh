# shellcheck shell=bash
# Must also run with the bash 3.2 that macOS ships.
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$here/../backup/lib.sh"
runtime="$here/runtime"
SITE_HOST=squicrates.ntnu.cc
TEMP_HOST=squicrates-temp.tsou.me
WORKFLOW=https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/actions/workflows/deploy-workers.yml
DELAY="${DELAY:-3}"

tunnel() { docker compose -f "$here/docker-compose.yml" "$@"; }

healthy() { [[ "$(curl -s -m 10 -o /dev/null -w '%{http_code}' "https://$1/api/v1/health" || true)" = 200 ]]; }

wait_for() { # <tries> <command...>
	local tries="${TRIES:-$1}"
	shift
	while ! "$@"; do
		tries=$((tries - 1))
		[[ "$tries" -gt 0 ]] || return 1
		sleep "$DELAY"
	done
}

site_runs() { docker exec socrates-nginx wget -q -O /dev/null --header="Host: $SITE_HOST" http://127.0.0.1/api/v1/health 2>/dev/null; }

# Visitors see no difference, so look for our own request in the nginx log of this computer.
traffic_is_here() {
	local check="$RANDOM$RANDOM$(date +%s)"
	curl -s -m 10 -o /dev/null "https://$SITE_HOST/api/v1/health?check=$check" || return 1
	[[ "$(docker logs --since 1m socrates-nginx 2>/dev/null)" == *"check=$check"* ]]
}
traffic_is_on_a_vm() { healthy "$SITE_HOST" && ! traffic_is_here; }

request_traffic() { # <OLD_VM | NEW_VM | TEMP_VM>: the workflow holds the Cloudflare token, not this computer
	if gh auth status >/dev/null 2>&1 &&
		(cd "$here" && gh workflow run deploy-workers.yml --ref main -f worker=proxy -f active_vm="$1"); then
		echo "==> 已請 GitHub 把流量指到 $1，約需 2 分鐘"
	else
		echo "==> 請開啟 $WORKFLOW"
		echo "    按 Run workflow：Branch 選 main，worker 選 proxy，active_vm 選 $1"
	fi
	echo "==> 等待流量改變"
}

stop_awake() {
	local pid
	pid="$(cat "$runtime/caffeinate.pid" 2>/dev/null || true)"
	if [[ -n "$pid" && "$(ps -p "$pid" -o comm= 2>/dev/null || true)" == *caffeinate ]]; then kill "$pid"; fi
	rm -f "$runtime/caffeinate.pid"
}
