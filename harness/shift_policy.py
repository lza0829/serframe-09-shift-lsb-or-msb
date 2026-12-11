"""移位次序口径的唯一裁决入口。

口径两面（同一运行内不中途换面）：
  lsb = shift_lsb 低位先出（首个数据位落 bit0，标准 UART，收字 == 发送字节）
  msb = shift_msb 高位先出（首个数据位落 bit7，收字 == 发送字节按位翻转）

选择优先级：环境变量 SF_SHIFT_POLICY（兼容 SHIFT_POLICY/SF_POLICY/POLICY）
> data/runs/shift_policy 持久选择（页面切换或 python3 -m harness.shift_policy lsb/msb）
> 出厂 lsb。

所有脚本、页面与通关并卷都经本模块取同一口径，进程重启/冷启动不会改换。
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY_FILE = ROOT / "data" / "runs" / "shift_policy"

LSB = "lsb"
MSB = "msb"

ALIASES = {
    "lsb": LSB,
    "shift_lsb": LSB,
    "low": LSB,
    "lowfirst": LSB,
    "0": LSB,
    "低位先出": LSB,
    "低位": LSB,
    "低先": LSB,
    "msb": MSB,
    "shift_msb": MSB,
    "high": MSB,
    "highfirst": MSB,
    "1": MSB,
    "高位先出": MSB,
    "高位": MSB,
    "高先": MSB,
}

LABELS = {
    LSB: "shift_lsb 低位先出",
    MSB: "shift_msb 高位先出",
}

ENV_KEYS = ("SF_SHIFT_POLICY", "SHIFT_POLICY", "SF_POLICY", "POLICY")


def normalize(token: str | None) -> str | None:
    if token is None:
        return None
    raw = str(token).strip()
    if not raw:
        return None
    if raw.lower() in ALIASES:
        return ALIASES[raw.lower()]
    return ALIASES.get(raw)


def active_policy() -> str:
    for key in ENV_KEYS:
        pol = normalize(os.environ.get(key))
        if pol:
            return pol
    if POLICY_FILE.exists():
        pol = normalize(POLICY_FILE.read_text(encoding="utf-8").strip())
        if pol:
            return pol
    return LSB


def set_policy(policy: str) -> str:
    pol = normalize(policy)
    if pol not in (LSB, MSB):
        raise ValueError(f"unknown shift policy: {policy!r}")
    POLICY_FILE.parent.mkdir(parents=True, exist_ok=True)
    POLICY_FILE.write_text(pol + "\n", encoding="utf-8")
    return pol


def msb_flag(policy: str | None = None) -> int:
    return 1 if (normalize(policy) or active_policy()) == MSB else 0


def policy_label(policy: str | None = None) -> str:
    return LABELS.get(normalize(policy) or active_policy(), LABELS[LSB])


if __name__ == "__main__":
    import sys

    print(set_policy(sys.argv[1]) if len(sys.argv) > 1 else active_policy())
