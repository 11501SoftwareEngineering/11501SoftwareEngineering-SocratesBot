# production deployment: sudo make -C devops deploy

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.NOTPARALLEL:
export COMPOSE_IGNORE_ORPHANS := 1

.PHONY: deploy
deploy: prod-check images-prod db-prod frontend-prod-build backend-prod-deploy nginx-prod monitoring-prod prod-status

.PHONY: prod-check
prod-check: prod/db_default_user_password.txt ../backend/.env prod/monitoring.env
	@get() { sed -n "s/^[[:space:]]*$$2[[:space:]]*=[[:space:]]*//p" "$$1" 2>/dev/null | tail -n 1 | tr -d "\"'\r"; }; \
	errors=(); \
	docker info >/dev/null 2>&1 || errors+=("無法連線 Docker daemon，請用 sudo 執行"); \
	case "$$(get ../backend/.env APP_ENV)" in development|test|"") errors+=("backend/.env：APP_ENV 必須是 production");; esac; \
	[ "$$(get ../backend/.env POSTGRES_PASSWORD)" = "$$(cat prod/db_default_user_password.txt)" ] || errors+=("backend/.env：POSTGRES_PASSWORD 與 devops/prod/db_default_user_password.txt 不一致"); \
	for key in JWT_SECRET_KEY TEACHER_API_KEY_SECRET; do \
	  val="$$(get ../backend/.env $${key})"; \
	  if [ $${#val} -lt 32 ] || [ "$${val#change_me}" != "$${val}" ]; then errors+=("backend/.env：$${key} 未設定或仍是範例值（openssl rand -hex 32）"); fi; \
	done; \
	for key in GRAFANA_ADMIN_PASSWORD GRAFANA_DB_PASSWORD POSTGRES_EXPORTER_PASSWORD; do \
	  val="$$(get prod/monitoring.env $${key})"; \
	  [[ "$${val}" =~ ^[0-9a-f]{32,}$$ ]] || errors+=("devops/prod/monitoring.env：$${key} 未設定或不是 hex（openssl rand -hex 24）"); \
	done; \
	if [ -n "$$(get prod/monitoring.env MONITORING_PEER)" ] && ! [[ "$$(get prod/monitoring.env MONITORING_VM)" =~ ^[a-z0-9-]+$$ ]]; then errors+=("devops/prod/monitoring.env：設了 MONITORING_PEER 時，MONITORING_VM 要填這台的名稱（小寫英文、數字、-），例如 old 或 new"); fi; \
	if [ -d ../backend/config.yaml ]; then errors+=("backend/config.yaml 是目錄：掛載時檔案不存在會自動建立目錄，請刪除後放入正確的檔案"); \
	elif [ ! -f ../backend/config.yaml ]; then echo "[warn] backend/config.yaml 不存在，SUPER_ADMIN_ACCOUNTS 將為空" >&2; \
	elif [ -z "$$(find -L ../backend/config.yaml \( -perm -004 -o -user 1000 -perm -400 \))" ]; then errors+=("backend/config.yaml：backend 容器以 uid 1000 執行，讀不到這個檔案（chmod 644 backend/config.yaml）"); fi; \
	if [ $${#errors[@]} -gt 0 ]; then printf '[error] %s\n' "$${errors[@]}" >&2; exit 1; fi

# Only commits with a version tag have published images; any other commit is built here.
.PHONY: images-prod
images-prod: prod-check
	@tag="sha-$$(git rev-parse --short=7 HEAD)"; \
	pull() { docker pull "ghcr.io/11501softwareengineering/$$1:$${tag}"; }; \
	use() { docker tag "ghcr.io/11501softwareengineering/$$1:$${tag}" "$$1:latest"; docker rmi "ghcr.io/11501softwareengineering/$$1:$${tag}" >/dev/null; }; \
	if ! git describe --exact-match --tags --match 'v[0-9]*' HEAD >/dev/null 2>&1; then \
	  echo "==> 目前的 commit 沒有版本標籤，在本機建置"; \
	elif pull socrates-backend && pull socrates-frontend; then \
	  use socrates-backend; use socrates-frontend; exit 0; \
	else \
	  echo "[warn] 無法從 GHCR 取得映像檔，改在本機建置" >&2; \
	fi; \
	docker compose -f prod/docker-compose.frontend.yml build; \
	docker compose -f prod/docker-compose.backend.yml build

.PHONY: network-check
network-check:
	@subnet="$$(docker network inspect db-network-prod --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}' 2>/dev/null || true)"; \
	if [ -n "$${subnet}" ] && [ "$${subnet}" != 10.200.200.0/24 ]; then \
	  echo "==> db-network-prod 網段是 $${subnet}，移除掛在上面的容器並以 10.200.200.0/24 重建（volume 保留）"; \
	  ids="$$(docker ps -aq --filter network=db-network-prod)"; \
	  if [ -n "$${ids}" ]; then docker rm -f $${ids}; fi; \
	  docker network rm db-network-prod; \
	fi

.PHONY: redis-volume-fix
redis-volume-fix:
	@if docker volume inspect prod_redis_data_prod >/dev/null 2>&1 \
	    && [ "$$(docker run --rm -v prod_redis_data_prod:/data alpine stat -c %u /data)" != 999 ]; then \
	  echo "==> prod_redis_data_prod 擁有者改為 999"; \
	  docker run --rm -v prod_redis_data_prod:/data alpine chown -R 999:999 /data; \
	fi

.PHONY: db-prod
db-prod: prod-check network-check redis-volume-fix
	docker compose -f prod/docker-compose.db.yml up -d --wait --wait-timeout 120

.PHONY: db-prod-down
db-prod-down: nginx-prod-down monitoring-prod-down backend-prod-down
	docker compose -f prod/docker-compose.db.yml down

.PHONY: db-dev
db-dev:
	docker compose -f dev/docker-compose.db.yml up

.PHONY: db-dev-down
db-dev-down:
	docker compose -f dev/docker-compose.db.yml down

.PHONY: backend-prod-deploy
backend-prod-deploy: prod-check images-prod
	docker compose -f prod/docker-compose.backend.yml run --rm --no-deps -T backend uv run --frozen python scripts/run_alembic.py upgrade head
	docker compose -f prod/docker-compose.backend.yml up -d --force-recreate --wait --wait-timeout 180
	@if [ "$$(docker inspect -f '{{.State.Running}}' socrates-nginx 2>/dev/null)" = true ]; then docker exec socrates-nginx nginx -s reload; fi

.PHONY: backend-prod-build
backend-prod-build:
	docker compose -f prod/docker-compose.backend.yml up -d --build

.PHONY: backend-prod
backend-prod:
	docker compose -f prod/docker-compose.backend.yml up -d

.PHONY: backend-prod-down
backend-prod-down:
	docker compose -f prod/docker-compose.backend.yml down

.PHONY: frontend-dist
frontend-dist:
	mkdir -p ../frontend/dist
	@if [ "$$(id -u)" = 0 ]; then chown -R 1000:1000 ../frontend/dist; \
	else docker run --rm -v "$(abspath ../frontend/dist):/dist" alpine chown -R 1000:1000 /dist; fi

.PHONY: frontend-prod-build
frontend-prod-build: images-prod frontend-dist
	docker compose -f prod/docker-compose.frontend.yml run --rm -T frontend-builder

.PHONY: frontend-built-check
frontend-built-check:
	@test -f ../frontend/dist/index.html || { echo "[error] ../frontend/dist/index.html 不存在，請先執行 sudo make -C devops frontend-prod-build" >&2; exit 1; }

# nginx.conf 寫壞會直接停機，需要時先跑 nginx -t 再重建。
.PHONY: nginx-prod
nginx-prod: frontend-dist frontend-built-check
	docker compose -f prod/docker-compose.nginx.yml up -d --force-recreate

.PHONY: nginx-prod-down
nginx-prod-down:
	docker compose -f prod/docker-compose.nginx.yml down

.PHONY: prod-status
prod-status:
	docker ps --filter network=db-network-prod --format 'table {{.Names}}\t{{.Status}}'
	for i in 1 2 3 4 5; do \
	  docker exec socrates-nginx wget -q -O /dev/null --header='Host: squicrates.ntnu.cc' http://127.0.0.1/ && \
	  docker exec socrates-nginx wget -q -O /dev/null --header='Host: squicrates.ntnu.cc' http://127.0.0.1/api/v1/health && exit 0; \
	  sleep 2; \
	done; exit 1
	@if [ -n "$$(docker ps -q --filter network=db-network-prod --filter status=restarting)" ]; then echo "[error] 有容器在 Restarting，請看 docker logs" >&2; exit 1; fi

# ---------------------------------------------------------------------------
# Database backup (see devops/prod/README.md)
BACKUP_USER ?= $(SUDO_USER)

.PHONY: backup-install
backup-install:
	@[ "$$(id -u)" = 0 ] || { echo "[error] 請用 sudo 執行" >&2; exit 1; }
	@id "$(BACKUP_USER)" >/dev/null || { echo "[error] 請指定 BACKUP_USER" >&2; exit 1; }
	@test -f prod/backup.env || { echo "[error] 請先依 prod/backup.env.example 建立 prod/backup.env" >&2; exit 1; }
	for unit in backup/systemd/*; do \
	  sed -e 's|@USER@|$(BACKUP_USER)|' -e 's|@REPO@|$(abspath ..)|' "$$unit" > "/etc/systemd/system/$$(basename "$$unit")"; \
	done
	systemctl daemon-reload
	systemctl enable --now squicrates-backup.timer squicrates-backup-check.timer

.PHONY: backup-uninstall
backup-uninstall:
	systemctl disable --now squicrates-backup.timer squicrates-backup-check.timer
	rm -f /etc/systemd/system/squicrates-backup.* /etc/systemd/system/squicrates-backup-check.*
	systemctl daemon-reload

.PHONY: backup-test
backup-test:
	backup/test.sh

# ---------------------------------------------------------------------------
# Switching between the two VMs (see devops/edge-router/README.md)

.PHONY: deploy-standby
deploy-standby: prod-check images-prod db-prod frontend-prod-build

.PHONY: agent-install
agent-install:
	@[ "$$(id -u)" = 0 ] || { echo "[error] 請用 sudo 執行" >&2; exit 1; }
	@id "$(BACKUP_USER)" >/dev/null || { echo "[error] 請指定 BACKUP_USER" >&2; exit 1; }
	@test -f prod/agent.env && test -f prod/backup.env || { echo "[error] 請先建立 prod/agent.env 與 prod/backup.env" >&2; exit 1; }
	sed -e 's|@USER@|$(BACKUP_USER)|' -e 's|@REPO@|$(abspath ..)|' edge-router/agent/squicrates-agent.service > /etc/systemd/system/squicrates-agent.service
	systemctl daemon-reload
	systemctl enable squicrates-agent
	systemctl restart squicrates-agent

.PHONY: agent-uninstall
agent-uninstall:
	systemctl disable --now squicrates-agent
	rm -f /etc/systemd/system/squicrates-agent.service
	systemctl daemon-reload

.PHONY: agent-test
agent-test:
	cd edge-router/agent && python3 -B -m unittest test_agent test_preflight
	edge-router/agent/test.sh

# ---------------------------------------------------------------------------
# Run the site on this computer when both VMs are down (see devops/temp-site/README.md)

.PHONY: temp-tunnel temp-on temp-off temp-test
temp-tunnel temp-on temp-off temp-test: temp-%:
	@temp-site/$*.sh

# ---------------------------------------------------------------------------
# Monitoring: Grafana + Prometheus + exporters, Alloy → Tempo / Loki (see devops/prod/README.md)
# Passwords: prod/monitoring.env / dev/monitoring.env (copy prod/monitoring.env.example)

MONITORING_PROD := docker compose --env-file prod/monitoring.env -f prod/docker-compose.monitoring.yml
MONITORING_DEV := docker compose --env-file ../backend/.env --env-file dev/monitoring.env -f dev/docker-compose.monitoring.yml

# $(1)=postgres container, $(2)=env file with the passwords, $(3)=db user, $(4)=db name
define monitoring_db_roles
	@get() { sed -n "s/^[[:space:]]*$$2[[:space:]]*=[[:space:]]*//p" "$$1" 2>/dev/null | tail -n 1 | tr -d "\"'\r"; }; \
	for key in GRAFANA_DB_PASSWORD POSTGRES_EXPORTER_PASSWORD; do \
	  [[ "$$(get $(2) $${key})" =~ ^[0-9a-f]{32,}$$ ]] || { echo "[error] $(2)：$${key} 未設定或不是 hex（openssl rand -hex 24）" >&2; exit 1; }; \
	done; \
	{ printf "\\set grafana_password '%s'\n\\set exporter_password '%s'\n" \
	    "$$(get $(2) GRAFANA_DB_PASSWORD)" "$$(get $(2) POSTGRES_EXPORTER_PASSWORD)"; \
	  cat monitoring/sql/monitoring_roles.sql; } \
	| docker exec -i $(1) psql -q -U $(3) -d $(4)
	@echo "==> grafana_ro / postgres_exporter 權限已更新"
endef

# 每次 migration 後都要重跑（新欄位、重建的表不會自動有權限）
.PHONY: monitoring-db-roles
monitoring-db-roles: prod-check
	$(call monitoring_db_roles,squicrates-postgres-prod,prod/monitoring.env,postgres,production)

.PHONY: monitoring-prod
monitoring-prod: prod-check
	@$(MAKE) --no-print-directory monitoring-db-roles || { \
	  if source backup/lib.sh && is_active_host; then exit 1; fi; \
	  echo "[warn] 這台是待命機，資料庫還沒有網站的資料表。接手時會自動補上監控權限" >&2; }
	$(MONITORING_PROD) up -d --wait --wait-timeout 120

.PHONY: monitoring-prod-down
monitoring-prod-down:
	$(MONITORING_PROD) down

# Opens the stores to the tailnet only. The Tailscale policy limits them to the other VM.
.PHONY: monitoring-share
monitoring-share:
	for port in 3100 4317 9090; do tailscale serve --bg --tcp "$$port" "tcp://127.0.0.1:$$port"; done
	tailscale serve status

.PHONY: monitoring-test
monitoring-test:
	monitoring/test/test.sh

prod/monitoring.env:
	@echo "[error] 沒有 devops/prod/monitoring.env：複製 prod/monitoring.env.example，三個值用 openssl rand -hex 24" >&2; exit 1

dev/monitoring.env:
	@echo "[error] 沒有 devops/dev/monitoring.env：複製 prod/monitoring.env.example，三個值用 openssl rand -hex 24" >&2; exit 1

# make db-reset 之後要重跑
.PHONY: monitoring-dev-db-roles
monitoring-dev-db-roles: dev/monitoring.env
	@get() { sed -n "s/^[[:space:]]*$$2[[:space:]]*=[[:space:]]*//p" "$$1" 2>/dev/null | tail -n 1 | tr -d "\"'\r"; }; \
	$(MAKE) --no-print-directory _monitoring-dev-db-roles DB_USER="$$(get ../backend/.env POSTGRES_USER)" DB_NAME="$$(get ../backend/.env POSTGRES_DB)"

.PHONY: _monitoring-dev-db-roles
_monitoring-dev-db-roles:
	$(call monitoring_db_roles,squicrates-postgres-dev,dev/monitoring.env,$(DB_USER),$(DB_NAME))

.PHONY: monitoring-dev
monitoring-dev: monitoring-dev-db-roles
	$(MONITORING_DEV) up -d

.PHONY: monitoring-dev-down
monitoring-dev-down:
	$(MONITORING_DEV) down
