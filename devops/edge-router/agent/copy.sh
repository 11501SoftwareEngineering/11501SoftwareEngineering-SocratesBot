#!/usr/bin/env bash
# Works on copies of the database only. The live one is never migrated here.
here="$(cd "$(dirname "$0")" && pwd)"
source "$here/../../backup/lib.sh"
host="${HOST_CTL:-$here/host.sh}"
rehearsal="${DB_NAME}_rehearsal"

sql() { docker exec -i "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -qAt "$@"; }
drop() { sql -c "DROP DATABASE IF EXISTS $1 WITH (FORCE)"; }

latest_backup() {
	local files=("$BACKUP_DIR"/minute/*.dump)
	[[ -f "${files[-1]}" ]] || fail "沒有任何備份"
	echo "${files[-1]}"
}

create() { # <live | latest> <database>
	local file
	drop "$2"
	if [[ "$1" = latest ]]; then
		file="$(latest_backup)"
	else
		file="$(mktemp)"
		# shellcheck disable=SC2064
		trap "rm -f '$file'" EXIT
		docker exec "$DB_CONTAINER" pg_dump -U postgres -Fc "$DB_NAME" >"$file"
	fi
	"$here/../../backup/restore.sh" "$file" "$2" >&2
}

case "${1:-}" in
backup-revision)
	file="$(latest_backup)"
	docker exec -i "$DB_CONTAINER" pg_restore --data-only --table=alembic_version --file=- <"$file" |
		sed -n '/^COPY .*alembic_version/{n;p;}'
	;;
rehearse-upgrade)
	create "$2" "$rehearsal"
	"$host" upgrade-copy "$rehearsal"
	;;
rehearse-downgrade)
	"$host" downgrade-copy "$rehearsal" "$2"
	drop "$rehearsal"
	;;
downgraded)
	create live "$2"
	"$host" downgrade-copy "$2" "$3"
	;;
drop)
	drop "$2"
	;;
*)
	fail "用法：copy.sh backup-revision | rehearse-upgrade <live|latest> | rehearse-downgrade <版本> | downgraded <db> <版本> | drop <db>"
	;;
esac
