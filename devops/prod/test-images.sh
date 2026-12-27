#!/usr/bin/env bash
set -euo pipefail

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/bin" "$work/repo/devops"
cp "$(dirname "$0")/../Makefile" "$work/repo/devops/"
cat >"$work/bin/docker" <<'SH'
#!/usr/bin/env bash
echo "$*" >>"$LOG"
[[ "$1" != pull || -z "$FAIL" || "$2" != *"$FAIL"* ]]
SH
chmod +x "$work/bin/docker"
cd "$work/repo"
git init -q
git config user.name test
git config user.email test@example.com
git config commit.gpgsign false
git config tag.gpgsign false
git commit -q --allow-empty -m test

check() { # <name> <image that fails to download> <expected pulls, tags, builds>
	: >"$work/log"
	PATH="$work/bin:$PATH" LOG="$work/log" FAIL="$2" make -s -C devops -o prod-check images-prod >/dev/null 2>&1
	local actual
	actual="$(grep -c '^pull' "$work/log" || true) $(grep -c '^tag' "$work/log" || true) $(grep -c 'build$' "$work/log" || true)"
	[[ "$actual" = "$3" ]] || { echo "FAILED - $1: expected $3, got $actual" >&2; exit 1; }
	echo "ok - $1"
}

check "builds a commit without a tag" "" "0 0 2"
git tag unrelated
check "ignores tags that are not versions" "" "0 0 2"
git tag v1.2.3
check "uses the published images for a version tag" "" "2 2 0"
check "builds when GHCR is unavailable" socrates-backend "1 0 2"
check "does not mix a pulled image with a built one" socrates-frontend "2 0 2"
