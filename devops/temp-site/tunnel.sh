#!/usr/bin/env bash
# Run once by the owner of tsou.me, with cf logged in. Prints the token that temp-on asks for.
source "$(dirname "$0")/lib.sh"

NAME=squicrates-temp
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
cf_json() { cf "$@" </dev/null 2>"$log" | sed -n '/^[[{"]/,$p'; }

for tool in cf jq; do command -v "$tool" >/dev/null || fail "找不到 $tool"; done

tunnels="$(cf_json tunnels list --name "$NAME" --is-deleted=false)" || fail "讀不到 tunnel，請先執行 cf auth login"
id="$(jq -r --arg name "$NAME" '[.[] | select(.name == $name)][0].id // ""' <<<"$tunnels")"
if [[ -z "$id" ]]; then
	id="$(cf_json tunnels create --name "$NAME" --config-source cloudflare | jq -r .id)" || fail "無法建立 tunnel"
fi
[[ "$id" =~ ^[0-9a-f-]{36}$ ]] || fail "讀不到 tunnel id"
config="$(jq -nc --arg host "$TEMP_HOST" --arg site "$SITE_HOST" '{config: {ingress: [
	{hostname: $host, service: "http://socrates-nginx:80", originRequest: {httpHostHeader: $site}},
	{service: "http_status:404"}]}}')"
cf_json tunnels config update "$id" --body "$config" >/dev/null || fail "無法設定 tunnel"

target="$id.cfargotunnel.com"
records="$(cf_json dns records list --zone tsou.me --name "$TEMP_HOST")" || fail "讀不到 DNS"
current="$(jq -r '[.[].content] | join(" ")' <<<"$records")"
if [[ -z "$current" ]]; then
	body="$(jq -nc --arg name "$TEMP_HOST" --arg content "$target" '{type: "CNAME", name: $name, content: $content, proxied: true, ttl: 1}')"
	cf_json dns records create --zone tsou.me --body "$body" >/dev/null || fail "無法建立 DNS"
elif [[ "$current" != "$target" ]]; then
	fail "$TEMP_HOST 已經指向 ${current}，沒有修改"
fi

token="$(cf_json tunnels token get "$id" | grep -oE 'eyJ[A-Za-z0-9+/=_-]+')" || fail "讀不到 tunnel token"
echo "tunnel 已就緒。把這個 token 存進密碼管理器，再分享給負責的組員：" >&2
echo "$token"
