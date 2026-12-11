"""串帧交付总验收：两道独立绿灯门 + 钩子真实接入 + 邻线隔离 + 双次序矩阵对调。

用法：
    python3 -m harness.acceptance            # 全量：重跑门禁 + lsb/msb 两批矩阵
    python3 -m harness.acceptance --active   # 联调用：只核当前次序账目与既有门日志/邻线探针
    python3 -m harness.acceptance --json     # 只输出 JSON 简报

退出码：全部通过为 0，否则 1。报告落 data/runs/acceptance.json 与 acceptance.log。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from harness import dual_slot, shift_policy as sp, shiftcheck as sc, synth_parse

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"

# 两道独立验收门：位移波形门 与 综合晾单门。二者不得互相顶替。
GATES = [
    {
        "key": "wave_gate",
        "title": "位移波形门（run_shift.sh，SHIFT_WAVE_PASS 且四组全过）",
        "script": "run_shift.sh", "log_dir": RUNS, "log_glob": "shift_*.log",
        "markers": ["SHIFT_WAVE_PASS", "TB_PASS shift"], "latch": False,
    },
    {
        "key": "synth_gate",
        "title": "综合晾单门（run_synth.sh，SYNTH_PASS 且无锁存）",
        "script": "run_synth.sh", "log_dir": RUNS, "log_name": "synth.log",
        "markers": ["SYNTH_PASS"], "latch": True,
    },
]

# 旁路钩/邻线/回路门（通关并卷也要求）
HOOK_GATES = [
    {"key": "neighbor_gate", "title": "邻线双线钩门（run_neighbor.sh，TB_PASS neighbor）",
     "script": "run_neighbor.sh", "log_name": "neighbor.log",
     "markers": ["TB_PASS neighbor", "DUAL_ISOLATION_OK", "NEIGHBOR_PASS"]},
    {"key": "hooks_gate", "title": "旁路钩真实接入（run_hooks.sh，DUAL_ISOLATION_OK）",
     "script": "run_hooks.sh", "log_name": "hooks.log",
     "markers": ["DUAL_ISOLATION_OK", "HOOKS_PASS"]},
    {"key": "loop_gate", "title": "波形回路门（run_sim.sh，TB_PASS loopback）",
     "script": "run_sim.sh", "log_name": "sim.log",
     "markers": ["TB_PASS loopback", "SIM_PASS"]},
]


def _chk(cid: str, title: str, ok: bool, detail: str = "", group: str = "core") -> dict[str, Any]:
    return {"id": cid, "title": title, "ok": bool(ok), "detail": detail, "group": group}


def _run_script(script: str, timeout: int = 360, env: dict | None = None) -> tuple[int, str]:
    proc = subprocess.run(
        ["sh", str(ROOT / "scripts" / script)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=timeout, env=env,
    )
    return proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or "")


def _read_log(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def _gate_logs(g: dict[str, Any]) -> str:
    if g.get("log_glob"):
        return "\n".join(_read_log(p) for p in sorted(RUNS.glob(g["log_glob"])))
    return _read_log(RUNS / g["log_name"])


def check_gate(g: dict[str, Any], rerun: bool, env: dict | None = None) -> dict[str, Any]:
    rc = None
    run_tail = ""
    if rerun:
        try:
            rc, run_tail = _run_script(g["script"], env=env)
        except subprocess.TimeoutExpired:
            return _chk(g["key"], g["title"], False, f"{g['script']} 超时", group="gate")
    log = _gate_logs(g)
    if not log and rerun:
        log = run_tail
    missing = [m for m in g["markers"] if m not in log]
    latch_hit = synth_parse.latch_hit(log) if g.get("latch") else False
    ok = (rc in (0, None)) and not missing and not latch_hit
    detail = [f"script_rc={rc}"] if rc is not None else []
    detail.append("markers=" + ("齐全" if not missing else f"缺 {missing}"))
    if g.get("latch"):
        detail.append(f"latch_hit={latch_hit}")
    return _chk(g["key"], g["title"], ok, "；".join(detail), group="gate")


def check_dual_probe() -> tuple[dict[str, Any], dict[str, Any]]:
    probe = dual_slot.probe_parallel()
    chk = _chk(
        "dual_isolation",
        "邻线禁串：双线程并行私有读取左右两槽移位解码，彼此分开且不被串改",
        probe["ok"],
        (f"甲 {probe['a']}→解码 {probe['decoded_a']}（{probe['edge_count_a']} 沿，自洽={probe['consistent_a']}）；"
         f"乙 {probe['b']}→解码 {probe['decoded_b']}（{probe['edge_count_b']} 沿，自洽={probe['consistent_b']}）；"
         f"{probe['note']}"),
        group="neighbor",
    )
    return chk, probe


def _cold_start_policy() -> str:
    env = {k: v for k, v in os.environ.items() if k not in sp.ENV_KEYS}
    proc = subprocess.run(
        [sys.executable, "-c", "from harness import shift_policy as p; print(p.active_policy())"],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60,
    )
    return (proc.stdout or "").strip()


def check_persistence() -> dict[str, Any]:
    active = sp.active_policy()
    cold = _cold_start_policy()
    pf = sp.POLICY_FILE
    persisted = (pf.exists() and sp.normalize(pf.read_text(encoding="utf-8").strip()) == active) or (
        not pf.exists() and active == sp.LSB
    )
    ok = cold == active and active in (sp.LSB, sp.MSB) and persisted
    return _chk(
        "policy_persist",
        "移位次序持久化：冷启动新进程仍锁定同一套次序",
        ok,
        f"当前={active}（{sp.LABELS[active]}）；冷启动读数={cold}；"
        f"持久文件={'存在 ' + pf.read_text(encoding='utf-8').strip() if pf.exists() else '缺省出厂 lsb'}",
        group="policy",
    )


def _wave_gate_env(policy: str) -> dict:
    env = os.environ.copy()
    env["SF_SHIFT_POLICY"] = policy
    return env


def collect_full() -> dict[str, Any]:
    RUNS.mkdir(parents=True, exist_ok=True)
    started = time.time()
    checks: list[dict[str, Any]] = []

    # 两道独立门也必须真的各自亮绿（不借另一套次序报通过）。
    checks.append(check_gate(GATES[1], rerun=True))                       # 综合晾单门
    for g in HOOK_GATES:
        checks.append(check_gate(g, rerun=True))

    dual_chk, probe = check_dual_probe()
    checks.append(dual_chk)
    checks.append(check_persistence())

    accts: dict[str, Any] = {}
    for p in (sp.LSB, sp.MSB):
        acct = sc.run_batch(p)
        accts[p] = acct
        checks.extend(_chk("sc:" + c["name"], c["name"], c["ok"], c["detail"])
                      for c in sc.check_policy_accounts(acct))
        # 位移波形门：按该次序重跑，要求日志横幅与该次序一致
        gate = dict(GATES[0])
        gate["log_glob"] = f"shift_{p}.log"
        checks.append(check_gate(gate, rerun=True, env=_wave_gate_env(p)))
    checks.extend(_chk("swap:" + c["name"], c["name"], c["ok"], c["detail"], group="swap")
                  for c in sc.check_swap(accts[sp.LSB], accts[sp.MSB]))

    # 邻线双线程私有读：两档都要隔离且自洽
    for p in (sp.LSB, sp.MSB):
        pr = dual_slot.probe_parallel(p)
        checks.append(_chk(
            f"dual:{p}", f"邻线禁串在{p}次序下双线程私有解码分开",
            pr["ok"], f"甲解码 {pr['decoded_a']}；乙解码 {pr['decoded_b']}；{pr['note']}",
            group="neighbor",
        ))

    all_green = all(c["ok"] for c in checks)
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "full",
        "elapsed_sec": round(time.time() - started, 1),
        "active_policy": sp.active_policy(),
        "all_green": all_green,
        "checks": checks,
        "dual_probe": {k: v for k, v in probe.items() if k != "slots"},
        "matrix": {
            p: {
                "ok": a.get("ok"), "script_ok": a.get("script_ok"),
                "policy_msb": a.get("policy_msb"),
                "rx": {sid: g.get("rx_bytes", []) for sid, g in a.get("groups", {}).items()},
            }
            for p, a in accts.items()
        },
    }
    (RUNS / "acceptance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def collect_active() -> dict[str, Any]:
    RUNS.mkdir(parents=True, exist_ok=True)
    started = time.time()
    active = sp.active_policy()
    checks: list[dict[str, Any]] = []
    checks.append(check_gate(GATES[1], rerun=False))
    for g in HOOK_GATES:
        checks.append(check_gate(g, rerun=False))
    dual_chk, probe = check_dual_probe()
    checks.append(dual_chk)
    checks.append(check_persistence())

    acct = sc.load_accounts(active)
    if acct is None or not acct.get("ok"):
        acct = sc.run_batch(active)
    checks.extend(_chk("sc:" + c["name"], c["name"], c["ok"], c["detail"])
                  for c in sc.check_policy_accounts(acct))

    # 位移波形门：当前次序的一份日志必须与该次序横幅一致
    gate = dict(GATES[0])
    gate["log_glob"] = f"shift_{active}.log"
    checks.append(check_gate(gate, rerun=False, env=_wave_gate_env(active)))

    other = sp.MSB if active == sp.LSB else sp.LSB
    a_other = sc.load_accounts(other)
    swap_available = bool(a_other)
    if swap_available:
        a_lsb = acct if active == sp.LSB else a_other
        a_msb = acct if active == sp.MSB else a_other
        checks.extend(_chk("swap:" + c["name"], c["name"], c["ok"], c["detail"], group="swap")
                      for c in sc.check_swap(a_lsb, a_msb))
    else:
        checks.append(_chk("swap_matrix", "四组样本的整套对调矩阵（双次序账目齐备）", False,
                           "缺少另一套次序账目，请先跑全量验收 python3 -m harness.acceptance",
                           group="policy"))

    all_green = all(c["ok"] for c in checks)
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "active",
        "elapsed_sec": round(time.time() - started, 1),
        "active_policy": active,
        "all_green": all_green,
        "checks": checks,
        "dual_probe": {k: v for k, v in probe.items() if k != "slots"},
        "matrix": {
            active: {
                "ok": acct.get("ok"), "script_ok": acct.get("script_ok"),
                "policy_msb": acct.get("policy_msb"),
                "rx": {sid: g.get("rx_bytes", []) for sid, g in acct.get("groups", {}).items()},
            }
        },
        "swap_available": swap_available,
    }
    (RUNS / "acceptance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def render_text(report: dict[str, Any]) -> str:
    out: list[str] = []
    out.append("=" * 72)
    out.append(f"串帧交付验收  mode={report['mode']}  active={report['active_policy']} "
               f"({sp.LABELS.get(report['active_policy'], '')})  elapsed={report.get('elapsed_sec')}s")
    out.append("=" * 72)
    for c in report["checks"]:
        out.append(("[PASS] " if c["ok"] else "[FAIL] ") + c["title"])
        if c["detail"]:
            out.append("        " + c["detail"])
    out.append("-" * 72)
    if report["all_green"]:
        out.append("ACCEPT_ALL_GREEN：位移波形门、综合晾单门双绿；钩子真实接入；邻线隔离；"
                   "四组样本两档次序相反且第一/第二组整套对调。")
    else:
        n_bad = sum(1 for c in report["checks"] if not c["ok"])
        out.append(f"ACCEPT_HAS_FAILURES：{n_bad} 项未过，详见 data/runs/acceptance.json")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="串帧交付总验收")
    parser.add_argument("--active", action="store_true", help="只核当前次序与既有门日志")
    parser.add_argument("--json", action="store_true", help="仅输出 JSON 简报")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass

    report = collect_active() if args.active else collect_full()
    text = render_text(report)
    (RUNS / "acceptance.log").write_text(text + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps({"all_green": report["all_green"],
                          "report": str(RUNS / "acceptance.json"),
                          "log": str(RUNS / "acceptance.log")}, ensure_ascii=False))
    else:
        print(text)
    return 0 if report["all_green"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
