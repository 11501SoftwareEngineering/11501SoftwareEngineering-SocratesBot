#!/usr/bin/env bash
# Runs the production monitoring as two VMs that copy to each other, and as one VM without a peer.
set -euo pipefail
cd "$(dirname "$0")"
id="monsync$$"
work="$(mktemp -d)"
export GRAFANA_ADMIN_PASSWORD=x GRAFANA_DB_PASSWORD=x POSTGRES_EXPORTER_PASSWORD=x

stack() { # <a | b | single> <compose arguments>
	local vm="$1" peer=""
	shift
	case "$vm" in a) peer=vm-b ;; b) peer=vm-a ;; single) vm="" ;; esac
	TEST_NETWORK="$id-${vm:-single}" MONITORING_VM="$vm" MONITORING_PEER="$peer" docker compose --progress quiet \
		-p "$id-${vm:-single}" -f ../../prod/docker-compose.monitoring.yml -f override.yml "$@"
}
cleanup() {
	docker rm -f "$id"-{targets,link}-{a,b,single} >/dev/null 2>&1 || true
	for vm in a b single; do
		stack "$vm" down -v >/dev/null 2>&1 || true
		docker network rm "$id-$vm" >/dev/null 2>&1 || true
	done
	rm -rf "$work"
}
trap cleanup EXIT
die() {
	echo "FAILED - $1" >&2
	for vm in a b single; do docker logs --tail 15 "$id-$vm-alloy-1" 2>&1 | grep -E 'level=(warn|error)' >&2 || true; done
	exit 1
}
until_true() { # <seconds> <command...>
	local end=$((SECONDS + $1))
	shift
	until "$@"; do
		[[ $SECONDS -lt $end ]] || return 1
		sleep 2
	done
}

# Stands in for the backend and the exporters.
cat >"$work/targets.conf" <<'CONF'
server {
	listen 8000; listen 9187; listen 9121; listen 4040; listen 9115;
	location / { default_type text/plain; return 200 "test_metric 1\n"; }
}
CONF
# Stands in for tailscale serve: the only way from one VM to the other.
link() { # <vm>
	printf 'events {}\nstream {\n' >"$work/link-$1.conf"
	for port in 9090:prometheus 3100:loki 4317:tempo; do
		echo "server { listen ${port%:*}; proxy_pass $id-$1-${port#*:}-1:${port%:*}; }" >>"$work/link-$1.conf"
	done
	echo '}' >>"$work/link-$1.conf"
}

for vm in a b single; do
	docker network create "$id-$vm" >/dev/null
	docker run -d --name "$id-targets-$vm" --network "$id-$vm" --network-alias socrates-backend \
		--network-alias postgres-exporter --network-alias redis-exporter \
		--network-alias nginxlog-exporter --network-alias blackbox \
		-v "$work/targets.conf:/etc/nginx/conf.d/default.conf:ro" nginx:alpine >/dev/null
	stack "$vm" up -d prometheus tempo loki alloy
done
for vm in a b; do
	link "$vm"
	other=$([[ $vm = a ]] && echo b || echo a)
	docker create --name "$id-link-$vm" --network "$id-$vm" -v "$work/link-$vm.conf:/etc/nginx/nginx.conf:ro" nginx:alpine >/dev/null
	docker network connect --alias "vm-$vm" "$id-$other" "$id-link-$vm"
	docker start "$id-link-$vm" >/dev/null
done

get() { docker exec "$id-targets-$1" curl -sS --max-time 5 -G "${@:2}" 2>/dev/null || true; }
metric() { get "$1" http://socrates-prometheus:9090/api/v1/query --data-urlencode "query=$2" | jq -r '.data.result[0].value[1] // 0'; }
logs() { get "$1" http://socrates-loki:3100/loki/api/v1/query_range --data-urlencode "query={service_name=\"test\"} |= \"$2\"" | jq '[.data.result[]?.values[]] | length'; }
trace_vm() { get "$1" "http://socrates-tempo:3200/api/traces/$2" | jq -r '[.. | objects | select(.key? == "vm") | .value.stringValue] | join(",")' 2>/dev/null; }
send() { # <vm> <log text> <trace id>
	local now resource='"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"test"}}]}'
	now="$(date +%s)"
	docker exec "$id-targets-$1" curl -fsS -o /dev/null -H 'Content-Type: application/json' http://socrates-alloy:4318/v1/logs \
		-d "{\"resourceLogs\":[{$resource,\"scopeLogs\":[{\"logRecords\":[{\"timeUnixNano\":\"${now}000000000\",\"body\":{\"stringValue\":\"$2\"}}]}]}]}"
	docker exec "$id-targets-$1" curl -fsS -o /dev/null -H 'Content-Type: application/json' http://socrates-alloy:4318/v1/traces \
		-d "{\"resourceSpans\":[{$resource,\"scopeSpans\":[{\"spans\":[{\"traceId\":\"$3\",\"spanId\":\"00000000000000a1\",\"name\":\"t\",\"kind\":2,\"startTimeUnixNano\":\"${now}000000000\",\"endTimeUnixNano\":\"${now}100000000\"}]}]}]}"
}
equals() { [[ "$("${@:2}")" = "$1" ]]; }

for store in a b; do
	for source in a b; do
		until_true 60 equals 6 metric "$store" "count(up{vm=\"$source\"} == 1)" || die "$store has no metrics of $source"
	done
	equals 12 metric "$store" "count(up)" || die "$store has series that no VM sent"
done
echo "ok - both VMs store the metrics of both, marked with their VM"

trace_a=000000000000000000000000000000aa trace_b=000000000000000000000000000000bb
send a "log of a" "$trace_a"
send b "log of b" "$trace_b"
for store in a b; do
	for source in a b; do
		until_true 40 equals 1 logs "$store" "log of $source" || die "$store: log of $source"
		id_of="trace_$source"
		until_true 40 equals "$source" trace_vm "$store" "${!id_of}" || die "$store: trace of $source"
	done
done
echo "ok - both VMs store the logs and traces of both, once"

until_true 60 equals 6 metric single "count(up{vm=\"\"} == 1)" || die "metrics without a peer"
send single "log of single" "$trace_a"
until_true 40 equals 1 logs single "log of single" || die "log without a peer"
! docker logs "$id-single-alloy-1" 2>&1 | grep -qE 'level=(warn|error).*peer' || die "tries to reach a peer"
echo "ok - works alone when no peer is set"

late() { # <vm> <seconds ago>: prints the HTTP status
	python3 sample.py "$1" "$2" | docker exec -i "$id-targets-single" curl -s -o /dev/null -w '%{http_code}' --data-binary @- \
		-H 'Content-Encoding: snappy' -H 'Content-Type: application/x-protobuf' \
		-H 'X-Prometheus-Remote-Write-Version: 0.1.0' http://socrates-prometheus:9090/api/v1/write
}
equals 204 late here 0 || die "a current sample"
equals 204 late peer $((7 * 3600)) || die "a sample that arrives 7 hours late"
echo "ok - accepts metrics from an outage of several hours"

docker stop -t 1 "$id-link-b" >/dev/null
down="$(date +%s)"
send a "while b was away" 000000000000000000000000000000cc
until_true 30 equals 1 logs a "while b was away" || die "the running VM must keep its own logs"
sleep 32
[[ "$(metric a 'count_over_time(up{vm="a",job="backend"}[30s])')" -ge 1 ]] || die "the running VM must keep its own metrics"
equals 0 logs b "while b was away" || die "the test did not cut the connection"
up="$(date +%s)"
docker start "$id-link-b" >/dev/null
until_true 90 equals 1 logs b "while b was away" || die "logs were not sent after the connection returned"
until_true 60 equals a trace_vm b 000000000000000000000000000000cc || die "traces were not sent after the connection returned"
missed() { [[ "$(get b http://socrates-prometheus:9090/api/v1/query --data-urlencode "query=count_over_time(up{vm=\"a\",job=\"backend\"}[$((up - down))s])" --data-urlencode "time=$up" | jq -r '.data.result[0].value[1] // 0')" -ge 2 ]]; }
until_true 60 missed || die "metrics were not sent after the connection returned"
echo "ok - one VM keeps working while the other is away, and sends what it missed"

docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' | grep "$id-[a-z]*-\(alloy\|prometheus\|loki\|tempo\)" | sed "s/$id-/# memory: /" | sort
echo "all passed"
