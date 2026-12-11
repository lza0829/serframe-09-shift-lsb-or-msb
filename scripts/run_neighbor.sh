#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
. "$ROOT/scripts/eda_env.sh"
cd "$ROOT"
iverilog -g2012 -I rtl -o "$OUT/neighbor.vvp" \
  rtl/baud_gen.v rtl/uart_tx.v rtl/uart_rx.v rtl/shift_pick.v rtl/dual_lane.v \
  tb/tb_neighbor_dual.v
vvp "$OUT/neighbor.vvp" +SHIFT_MSB=0 | tee "$OUT/neighbor.log"
grep -q "TB_PASS" "$OUT/neighbor.log"
echo "NEIGHBOR_PASS" | tee -a "$OUT/neighbor.log"
