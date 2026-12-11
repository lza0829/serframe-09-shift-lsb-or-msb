#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
. "$ROOT/scripts/eda_env.sh"
# 位移旁路钩 + 双线旁路钩真实接入（非直通）
cd "$ROOT"
iverilog -g2012 -I rtl -o "$OUT/hooks.vvp" \
  rtl/mid_pulse.v rtl/sticky_err.v rtl/shift_pick.v rtl/dual_lane.v rtl/batch_lane.v rtl/break_watch.v \
  rtl/baud_gen.v rtl/uart_tx.v rtl/uart_rx.v \
  tb/tb_neighbor_dual.v
vvp "$OUT/hooks.vvp" +SHIFT_MSB=0 | tee "$OUT/hooks.log"
grep -q "DUAL_ISOLATION_OK" "$OUT/hooks.log"
echo "HOOKS_PASS" | tee -a "$OUT/hooks.log"
