#!/bin/sh
# EDA 工具链环境引导（被各 run_*.sh 在 ROOT 解析后 source）。
# 两种来源自动适配：
#   1) Docker/系统安装：iverilog/yosys 已在 PATH，本片段什么都不改；
#   2) 本沙箱免 root 解包的 Debian 工具链（若存在）：
#      优先用 /tmp/eda/wrap 的 iverilog/vvp 包装（带 -B 指向 /tmp/eda/base），
#      没有包装目录时退回 /tmp/eda/root/usr/bin，并补上解包出的多架构库目录。
# 用 EDA_ROOT 可覆盖解包位置。目录不存在时严格跳过，不留副作用。

EDA_ROOT="${EDA_ROOT:-/tmp/eda/root}"
EDA_WRAP="${EDA_WRAP:-/tmp/eda/wrap}"

if [ -x "$EDA_WRAP/iverilog" ]; then
  PATH="$EDA_WRAP:$PATH"
  export PATH
elif [ -x "$EDA_ROOT/usr/bin/iverilog" ]; then
  PATH="$EDA_ROOT/usr/bin:$PATH"
  export PATH
fi

if [ -d "$EDA_ROOT/usr/lib/x86_64-linux-gnu" ]; then
  LD_LIBRARY_PATH="$EDA_ROOT/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  export LD_LIBRARY_PATH
fi
