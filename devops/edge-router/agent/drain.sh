#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

"${HOST_CTL:-./host.sh}" stop
../../backup/send.sh --final
