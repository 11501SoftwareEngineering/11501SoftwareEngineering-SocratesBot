#!/usr/bin/env bash
source "$(dirname "$0")/lib.sh"

stamp="${1:-}" sum="${2:-}"
[[ "$stamp" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || fail "時間格式不對"
[[ "$sum" =~ ^[0-9a-f]{64}$ ]] || fail "sha256 格式不對"
if is_active_host; then fail "這台正在跑 backend，是主機，不接受備份"; fi

mkdir -p "$BACKUP_DIR"/{minute,hourly,daily}
incoming="$(mktemp "$BACKUP_DIR/.incoming.XXXXXX")"
trap 'rm -f "$incoming"' EXIT
cat >"$incoming"
[[ "$(sha256sum "$incoming" | cut -d' ' -f1)" = "$sum" ]] || fail "sha256 不符，丟棄這份備份"

mv "$incoming" "$BACKUP_DIR/minute/$stamp.dump"
latest="$(cat "$BACKUP_DIR/latest" 2>/dev/null || true)"
if [[ ! "$stamp" < "${latest%% *}" ]]; then
	echo "$stamp $sum" >"$BACKUP_DIR/.latest.tmp"
	mv "$BACKUP_DIR/.latest.tmp" "$BACKUP_DIR/latest"
fi

keep() {
	[[ -e "$BACKUP_DIR/$1/$2.dump" ]] || ln "$BACKUP_DIR/minute/$stamp.dump" "$BACKUP_DIR/$1/$2.dump"
	prune "$1" "$3"
}
prune() {
	local files=("$BACKUP_DIR/$1"/*.dump)
	local extra=$((${#files[@]} - $2))
	if [[ "$extra" -gt 0 ]]; then rm -f "${files[@]:0:extra}"; fi
}
keep hourly "${stamp:0:11}" 24
keep daily "${stamp:0:8}" 7
prune minute 60
echo "已接收 $stamp"
