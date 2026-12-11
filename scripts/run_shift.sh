#!/bin/sh
# 四组字节样本的移位批次：按当前移位次序跑 tb_shift，并落 SFACCT 账目日志。
# 口径来源优先级：SF_SHIFT_POLICY 环境变量 > data/runs/shift_policy 持久选择 > lsb。
# 取值兼容：lsb / shift_lsb / 低位先出 / 0 ；msb / shift_msb / 高位先出 / 1。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"

POL="${SF_SHIFT_POLICY:-}"
if [ -z "$POL" ] && [ -f "$OUT/shift_policy" ]; then
  POL="$(tr -d '[:space:]' < "$OUT/shift_policy")"
fi
[ -z "$POL" ] && POL="lsb"

case "$POL" in
  msb|shift_msb|MSB|SHIFT_MSB|high|1|高位先出|高位|高先)
    MSB_ARG=1; TOKEN=msb; LABEL="shift_msb 高位先出" ;;
  lsb|shift_lsb|LSB|SHIFT_LSB|low|0|低位先出|低位|低先|"")
    MSB_ARG=0; TOKEN=lsb; LABEL="shift_lsb 低位先出" ;;
  *)
    echo "SHIFT_FATAL unknown SF_SHIFT_POLICY=$POL" >&2
    exit 2 ;;
esac

LOG="$OUT/shift_${TOKEN}.log"
echo "SHIFT_POLICY token=$TOKEN msb=$MSB_ARG label=$LABEL"
RTL="rtl/baud_gen.v rtl/parity_unit.v rtl/uart_tx.v rtl/uart_rx.v rtl/break_watch.v rtl/mid_pulse.v rtl/sticky_err.v rtl/shift_pick.v rtl/dual_lane.v rtl/batch_lane.v rtl/uart_top.v"
iverilog -g2012 -I rtl -o "$OUT/shift_${TOKEN}.vvp" $RTL tb/tb_shift.v
vvp "$OUT/shift_${TOKEN}.vvp" +SHIFT_MSB="$MSB_ARG" 2>&1 | tee "$LOG"
grep -q "TB_PASS shift policy_msb=${MSB_ARG}" "$LOG"
echo "SHIFT_WAVE_PASS $TOKEN" | tee -a "$LOG"
