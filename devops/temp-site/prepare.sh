#!/usr/bin/env bash
# prepare.sh: create the settings that make deploy needs. Existing files are never changed.
source "$(dirname "$0")/lib.sh"

backend_env="$here/../../backend/.env"
prod="$here/../prod"
password_file="$prod/db_default_user_password.txt"
value() { sed -n "s/^[[:space:]]*$2[[:space:]]*=[[:space:]]*//p" "$1" | tail -n 1 | tr -d "\"'\r"; }

if [[ -f "$backend_env" && "$(value "$backend_env" APP_ENV)" != production ]]; then
	fail "backend/.env 是開發用的設定。請另外 clone 一份 repo 來上線"
fi

busy=""
for port in ${PORTS-80 3100 4317 5432 6379 8000 9090}; do
	if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then busy="$busy $port"; fi
done
if [[ -n "$busy" && -z "$(docker ps -q --filter "name=^$DB_CONTAINER$")" ]]; then
	fail "port$busy 已被占用，請先停止開發環境"
fi

if [[ ! -f "$password_file" ]]; then
	if [[ -f "$backend_env" ]]; then value "$backend_env" POSTGRES_PASSWORD; else openssl rand -hex 24; fi >"$password_file"
fi

if [[ ! -f "$backend_env" ]]; then
	key=""
	read -rsp "AI key（OpenRouter，直接按 Enter 略過）：" key || true
	echo
	cat >"$backend_env.tmp" <<ENV
APP_ENV=production
APP_NAME=Squicrates
APP_HOST=0.0.0.0
APP_PORT=8000
CORS_ORIGINS=["https://$SITE_HOST"]
POSTGRES_USER=postgres
POSTGRES_DB=$DB_NAME
POSTGRES_PASSWORD=$(cat "$password_file")
POSTGRES_PORT=5432
REDIS_PORT=6379
JWT_SECRET_KEY=$(openssl rand -hex 32)
JWT_ALGORITHM=HS256
TEACHER_API_KEY_SECRET=$(openssl rand -hex 32)
OPENAI_API_KEY=$key
ANTHROPIC_API_KEY=
ENV
	mv "$backend_env.tmp" "$backend_env"
	echo "[warn] 產生了新的 backend/.env。老師存在備份裡的 AI key 無法解密，要重新填寫" >&2
fi

if [[ ! -f "$prod/monitoring.env" ]]; then
	for name in GRAFANA_ADMIN_PASSWORD GRAFANA_DB_PASSWORD POSTGRES_EXPORTER_PASSWORD; do
		echo "$name=$(openssl rand -hex 24)"
	done >"$prod/monitoring.env"
fi
[[ -f "$prod/.env" ]] || echo "NGINX_BIND=127.0.0.1" >"$prod/.env"
config="$here/../../backend/config.yaml"
if [[ ! -f "$config" ]]; then
	echo "SUPER_ADMIN_ACCOUNTS: []" >"$config"
	chmod 644 "$config" # The backend container runs as uid 1000, and this file holds no secrets.
fi
