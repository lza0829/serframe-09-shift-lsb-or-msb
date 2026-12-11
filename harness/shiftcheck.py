"""四组字节样本的移位批次：运行、账目解析与两档对调裁决。

数据来源只有真实仿真日志 data/runs/shift_<policy>.log 中的 SFACCT 行
（由 tb/tb_shift.v 产生，收字来自真实 uart_rx 的 done/data）。
本模块不杜撰账目，只做解析、跨次序对调校验与页面表格装配。

四组字节（数据位宽与起止位数不变，全部组在同一批次内按同一次序解码）：
  fork_a  0x96  分叉组一
  fork_b  0x69  分叉组二（fork_a 的按位翻转）
  fork_c  0xB4  分叉组三（另一比特排列）
  sym     0x3C  对称对照组（按位翻转后仍是自身，两档本就同值）
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from harness import shift_policy as sp

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"

# sent 为发送字节；两侧次序都由同一批沿拍按各自规则回解，期望值由 RTL 实跑给出。
GROUPS: list[dict[str, Any]] = [
    {"id": "fork_a", "title": "分叉组一", "sent": 0x96, "paired": "fork_b", "role": "fork"},
    {"id": "fork_b", "title": "分叉组二", "sent": 0x69, "paired": "fork_a", "role": "fork"},
    {"id": "fork_c", "title": "分叉组三", "sent": 0xB4, "paired": None, "role": "fork"},
    {"id": "sym", "title": "对称对照组", "sent": 0x3C, "paired": None, "role": "sym"},
]
BY_ID = {g["id"]: g for g in GROUPS}


def bitrev(v: int) -> int:
    out = 0
    for i in range(8):
        out |= ((v >> i) & 1) << (7 - i)
    return out


def expect_for(policy: str, sent: int) -> int:
    return bitrev(sent) if sp.normalize(policy) == sp.MSB else sent


_RE_RUN = re.compile(r"SFACCT RUN policy_msb=(\d)")
_RE_COLD = re.compile(r"SFACCT COLD order=(\d) rx_order=(\d)")
_RE_SCEN = re.compile(r"SFACCT SCEN id=(?P<id>\S+) sent=(?P<sent>[0-9a-fA-F]{2}) "
                      r"expect=(?P<exp>[0-9a-fA-F]{2}) order=(?P<ord>\d) policy_msb=(?P<pm>\d)")
_RE_BEAT = re.compile(r"SFACCT BEAT id=(?P<id>\S+) beat=(?P<beat>\d+) cell=(?P<cell>\w+) "
                      r"level=(?P<lvl>[01]) order=(?P<ord>\d)")
_RE_RX = re.compile(r"SFACCT RX id=(?P<id>\S+) seq=(?P<seq>\d+) byte=(?P<byte>[0-9a-fA-F]{2}) "
                    r"order=(?P<ord>\d) fe=(?P<fe>[01]) pe=(?P<pe>[01])")
_RE_DONE = re.compile(r"SFACCT SCEN_DONE id=(?P<id>\S+) result=(?P<res>PASS|FAIL)(?P<rest>.*)")
_RE_ALL = re.compile(r"SFACCT_ALL_PASS policy_msb=(\d) failures=(\d)")
_RE_TEAR = re.compile(r"SFACCT ORDER_TEAR count=(\d+)")
_RE_BANNER = re.compile(r"TB_PASS shift policy_msb=(\d)")


def _empty(sid: str) -> dict[str, Any]:
    return {"id": sid, "header": None, "beats": [], "rx": [], "done": [], "ok": False}


def parse_log(text: str, policy: str | None = None) -> dict[str, Any]:
    m_run = _RE_RUN.search(text)
    policy_msb = int(m_run.group(1)) if m_run else sp.msb_flag(policy)
    resolved = policy or (sp.MSB if policy_msb else sp.LSB)
    acct: dict[str, Any] = {
        "policy": resolved,
        "policy_msb": policy_msb,
        "label": sp.LABELS.get(resolved, resolved),
        "cold_order": None,
        "cold_rx_order": None,
        "order_tear": 0,
        "all_pass": None,
        "failures": None,
        "banner": False,
        "groups": {},
    }
    for line in text.splitlines():
        if not line.startswith("SFACCT"):
            if "TB_PASS shift" in line:
                mb = _RE_BANNER.search(line)
                acct["banner"] = bool(mb and int(mb.group(1)) == policy_msb)
            continue
        if m := _RE_COLD.search(line):
            acct["cold_order"] = int(m.group(1))
            acct["cold_rx_order"] = int(m.group(2))
        elif m := _RE_SCEN.search(line):
            sid = m.group("id")
            g = acct["groups"].setdefault(sid, _empty(sid))
            g["header"] = {"sent": m.group("sent").upper(), "expect": m.group("exp").upper(),
                           "order": int(m.group("ord")), "policy_msb": int(m.group("pm"))}
        elif m := _RE_BEAT.search(line):
            g = acct["groups"].setdefault(m.group("id"), _empty(m.group("id")))
            g["beats"].append({"beat": int(m.group("beat")), "cell": m.group("cell"),
                               "level": int(m.group("lvl")), "order": int(m.group("ord"))})
        elif m := _RE_RX.search(line):
            g = acct["groups"].setdefault(m.group("id"), _empty(m.group("id")))
            g["rx"].append({"seq": int(m.group("seq")), "byte": m.group("byte").upper(),
                            "order": int(m.group("ord")), "fe": int(m.group("fe")),
                            "pe": int(m.group("pe"))})
        elif m := _RE_DONE.search(line):
            g = acct["groups"].setdefault(m.group("id"), _empty(m.group("id")))
            g["done"].append({"result": m.group("res"), "rest": m.group("rest").strip()})
        elif m := _RE_TEAR.search(line):
            acct["order_tear"] = int(m.group(1))
        elif m := _RE_ALL.search(line):
            acct["all_pass"] = int(m.group(1))
            acct["failures"] = int(m.group(2))

    for sid, g in acct["groups"].items():
        g["ok"] = bool(g["done"]) and all(d["result"] == "PASS" for d in g["done"])
        g["rx_bytes"] = [r["byte"] for r in g["rx"]]
        g["edge_bytes"] = _decode_edges(g["beats"], acct["policy_msb"])
    acct["ok"] = (
        acct["banner"]
        and acct["failures"] == 0
        and acct["order_tear"] == 0
        and acct["cold_order"] == policy_msb
        and acct["cold_rx_order"] == policy_msb
        and all(g["ok"] for g in acct["groups"].values())
        and len(acct["groups"]) == len(GROUPS)
    )
    return acct


def _decode_edges(beats: list[dict], msb: int) -> str:
    """用同一份发沿沿拍按给定次序回解字节（与收字成列必须一致）。"""
    bits: dict[int, int] = {}
    for b in beats:
        m = re.fullmatch(r"d([0-7])", b["cell"])
        if m:
            bits[int(m.group(1))] = b["level"]
    if len(bits) != 8:
        return ""
    value = 0
    for i in range(8):
        if msb:
            value |= bits[i] << (7 - i)
        else:
            value |= bits[i] << i
    return f"{value:02X}"


def run_batch(policy: str | None = None, timeout: int = 180) -> dict[str, Any]:
    p = sp.normalize(policy) or sp.active_policy()
    env = os.environ.copy()
    env["SF_SHIFT_POLICY"] = p
    proc = subprocess.run(
        ["sh", str(ROOT / "scripts" / "run_shift.sh")],
        cwd=str(ROOT), capture_output=True, text=True, timeout=timeout, env=env,
    )
    log_path = RUNS / f"shift_{p}.log"
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else (
        (proc.stdout or "") + "\n" + (proc.stderr or "")
    )
    acct = parse_log(log, p)
    acct["script_rc"] = proc.returncode
    acct["script_ok"] = proc.returncode == 0 and acct["ok"]
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / f"accounts_{p}.json").write_text(
        json.dumps(acct, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return acct


def load_accounts(policy: str | None = None) -> dict[str, Any] | None:
    p = sp.normalize(policy) or sp.active_policy()
    jp = RUNS / f"accounts_{p}.json"
    if jp.exists():
        try:
            return json.loads(jp.read_text(encoding="utf-8"))
        except Exception:
            pass
    lp = RUNS / f"shift_{p}.log"
    if lp.exists():
        return parse_log(lp.read_text(encoding="utf-8", errors="replace"), p)
    return None


def _chk(name: str, ok: bool, detail: str = "") -> dict[str, Any]:
    return {"name": name, "ok": bool(ok), "detail": detail}


def check_policy_accounts(acct: dict[str, Any]) -> list[dict[str, Any]]:
    """单次序内部：四组一致、沿拍回解==收字、发沿线拍次序与收字成列同档。"""
    p = acct.get("policy")
    msb = acct.get("policy_msb")
    checks: list[dict[str, Any]] = []
    checks.append(_chk(
        f"{p} 移位批次仿真门禁 SHIFT_WAVE_PASS",
        acct.get("script_ok", acct.get("banner", False)),
        f"banner={acct.get('banner')} failures={acct.get('failures')} "
        f"groups={len(acct.get('groups', {}))} order_tear={acct.get('order_tear')}",
    ))
    for meta in GROUPS:
        sid = meta["id"]
        g = acct["groups"].get(sid)
        if g is None:
            checks.append(_chk(f"{sid} 组账目存在", False, "日志中缺少该组"))
            continue
        want = f"{expect_for(p, meta['sent']):02X}"
        checks.append(_chk(
            f"{sid} 收字符合{p}次序", g["rx_bytes"] == [want],
            f"收字={g['rx_bytes']} 期望={want} 发送={meta['sent']:02X}",
        ))
        checks.append(_chk(
            f"{sid} 发沿线拍回解==收字", g["edge_bytes"] == want,
            f"沿拍回解={g['edge_bytes']} 收字={g['rx_bytes']}",
        ))
        orders = {b["order"] for b in g["beats"]}
        checks.append(_chk(
            f"{sid} 发沿线拍说明与收字成列同档",
            orders == {msb} and all(r["order"] == msb for r in g["rx"]),
            f"沿拍次序={sorted(orders)} 收字次序={sorted({r['order'] for r in g['rx']})} 口径={msb}",
        ))
    checks.append(_chk(
        "冷启动初始化后仍锁定同一套次序",
        acct.get("cold_order") == msb and acct.get("cold_rx_order") == msb,
        f"cold_order={acct.get('cold_order')} cold_rx_order={acct.get('cold_rx_order')} 口径={msb}",
    ))
    return checks


def check_swap(lsb: dict[str, Any], msb: dict[str, Any]) -> list[dict[str, Any]]:
    """换到对面后：分叉组一/二在收字成列中的结果须彼此对调；对称组不得变动。"""
    checks: list[dict[str, Any]] = []
    la = lsb["groups"].get("fork_a", {}).get("rx_bytes", [])
    lb = lsb["groups"].get("fork_b", {}).get("rx_bytes", [])
    ma = msb["groups"].get("fork_a", {}).get("rx_bytes", [])
    mb = msb["groups"].get("fork_b", {}).get("rx_bytes", [])
    lf = lsb["groups"].get("fork_c", {}).get("rx_bytes", [])
    mf = msb["groups"].get("fork_c", {}).get("rx_bytes", [])
    ls = lsb["groups"].get("sym", {}).get("rx_bytes", [])
    ms = msb["groups"].get("sym", {}).get("rx_bytes", [])
    checks.append(_chk("低位先出档分叉组一收原值", la == ["96"], f"lsb fork_a={la}"))
    checks.append(_chk("低位先出档分叉组二收原值", lb == ["69"], f"lsb fork_b={lb}"))
    checks.append(_chk("高位先出档分叉组一收翻转值", ma == ["69"], f"msb fork_a={ma}"))
    checks.append(_chk("高位先出档分叉组二收翻转值", mb == ["96"], f"msb fork_b={mb}"))
    checks.append(_chk(
        "换面后第一组与第二组收字彼此对调",
        la == mb and lb == ma and la != ma,
        f"lsb: a={la} b={lb} ; msb: a={ma} b={mb} -> a_lsb==b_msb 且 b_lsb==a_msb",
    ))
    checks.append(_chk("两组次序在同一份样本上解出的字节截然不同",
                       la != lb and ma != mb and la[0] != ma[0] if (la and lb and ma and mb) else False,
                       f"lsb a/b = {la}/{lb}；msb a/b = {ma}/{mb}"))
    checks.append(_chk("第三组不参与对调但对两档各自成立",
                       lf == ["B4"] and mf == ["2D"], f"lsb fork_c={lf} msb fork_c={mf}"))
    checks.append(_chk("对称对照组两档同值",
                       ls == ["3C"] and ms == ["3C"] and ls == ms,
                       f"lsb sym={ls} msb sym={ms}（按位翻转后仍为自身）"))
    return checks


def rx_table_rows(acct: dict[str, Any]) -> list[list[str]]:
    p = acct.get("policy")
    rows: list[list[str]] = []
    for meta in GROUPS:
        g = acct["groups"].get(meta["id"])
        rx = " ".join(g["rx_bytes"]) if g else "（未跑）"
        want = f"{expect_for(p, meta['sent']):02X}"
        verdict = "次序对齐" if g and g["rx_bytes"] == [want] else "冲突"
        kind = "对称对照（两档同值）" if meta["role"] == "sym" else "分叉（两档不同）"
        rows.append([meta["title"], f"{meta['sent']:02X}", kind, sp.LABELS[p], rx, verdict])
    return rows


def tx_table_rows(acct: dict[str, Any]) -> list[list[str]]:
    p = acct.get("policy")
    rows: list[list[str]] = []
    for meta in GROUPS:
        g = acct["groups"].get(meta["id"])
        if not g:
            rows.append([meta["title"], "（未跑）", "—", "—"])
            continue
        ordered = [b["order"] for b in g["beats"][:10]]
        order_note = ("逐格高位先出" if acct["policy_msb"] else "逐格低位先出")
        rows.append([
            meta["title"],
            f"{meta['sent']:02X}（{meta['sent']:08b}）",
            f"{len(g['beats'])} 格；{order_note}（前 {len(ordered)} 格次序标记 {ordered}）",
            f"沿拍回解 {g['edge_bytes']}｜收字 {' '.join(g['rx_bytes'])}",
        ])
    return rows


def summary_lines(acct: dict[str, Any]) -> list[str]:
    p = acct.get("policy")
    lines = [f"当前移位次序：{acct.get('label', sp.LABELS[p])}（冷启动默认从空闲等起位起步）"]
    for meta in GROUPS:
        g = acct["groups"].get(meta["id"])
        rx = " ".join(g["rx_bytes"]) if g else "未跑"
        lines.append(f"· {meta['title']}（发送 {meta['sent']:02X}）：收字成列 [{rx}]")
    return lines


def matrix() -> dict[str, Any]:
    return {"lsb": load_accounts(sp.LSB), "msb": load_accounts(sp.MSB),
            "active": sp.active_policy()}
