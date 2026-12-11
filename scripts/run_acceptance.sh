#!/bin/sh
# 串帧交付总验收：位移波形门 + 综合晾单门 + 钩子接入 + 邻线隔离 + 双次序矩阵对调。
# 全量（重跑所有门与两批矩阵）：sh scripts/run_acceptance.sh
# 联调快验（核既有日志 + 当前次序）：ACCEPT_ACTIVE=1 sh scripts/run_acceptance.sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
cd "$ROOT"

if [ "${ACCEPT_ACTIVE:-0}" = "1" ]; then
  python3 -m harness.acceptance --active
else
  python3 -m harness.acceptance
fi
echo "ACCEPTANCE_PASS"
