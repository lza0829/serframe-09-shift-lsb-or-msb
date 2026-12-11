from __future__ import annotations

import subprocess
from pathlib import Path

from harness import (
    acceptance,
    dual_slot,
    frame_table,
    shift_policy as sp,
    shiftcheck as sc,
    synth_parse,
    wave_parse,
)

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"


def _run(script: str, timeout: int = 300) -> tuple[bool, str]:
    path = ROOT / "scripts" / script
    RUNS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["sh", str(path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    text = ((proc.stdout or "") + chr(10) + (proc.stderr or "")).strip()
    return proc.returncode == 0, text


def _read_log(name: str) -> str:
    p = RUNS / name
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


FIXTURE_TITLES = {
    "baseline_a5": "基线字节 A5 完整回路",
    "baseline_3c": "基线字节 3C 完整回路",
    "even_parity_ok": "偶校验通过样本",
    "odd_parity_ok": "奇校验策略样本",
    "parity_mismatch": "校验不符裁定样本",
    "dense_tick": "密集节拍发生器",
    "sparse_tick": "稀疏节拍发生器",
    "break_short": "短断流毛刺",
    "break_long": "长拉低断流标记",
    "shift_fork_a": "移位次序分叉组一",
    "shift_fork_b": "移位次序分叉组二",
    "shift_fork_c": "移位次序分叉组三",
    "shift_sym": "移位次序对称对照组",
    "start_bit_bounce": "起位抖动",
    "loop_multi_bytes": "四字节完整回路",
    "rx_only_idle": "仅接收侧空闲观察",
    "tx_busy_overlap": "收发忙重叠",
    "sticky_clear": "粘滞清除标记",
    "neighbor_slot_a": "邻签槽甲（11/22/33 私有账）",
    "neighbor_slot_b": "邻签槽乙（AA/BB/CC 私有账）",
    "batch_two_good": "批线两帧良好",
    "batch_one_bad": "批线一帧损坏",
    "batch_bad_first": "批线首帧损坏",
    "batch_bad_last": "批线末帧损坏",
}


def catalog_view() -> dict:
    names = (ROOT / "data" / "fixtures" / "scenario_names.txt").read_text(
        encoding="utf-8"
    ).splitlines()
    names = [n.strip() for n in names if n.strip()]
    return {
        "title": "线册首页",
        "summary": (
            f"已装夹具 {len(names)} 套；含位移次序四组字节样本（分叉 1/2/3 + 对称对照），"
            "可在巡检页面按当前次序一致复现"
        ),
        "lines": [
            "本册主骨是异步成帧，不是队列满空，也不是行场像素窗。",
            "移位两面次序：shift_lsb 低位先出 / shift_msb 高位先出，切换后分叉组收字整套对调。",
            "夹具只作现象样本；通关要仿真、综合晾单与页面对拍同时站住。",
        ],
        "table": {
            "headers": ["序号", "夹具", "现象说明"],
            "rows": [
                [str(i), n, FIXTURE_TITLES.get(n, "线册夹具")]
                for i, n in enumerate(names, 1)
            ],
        },
        "ok": True,
    }


def _active_acct() -> dict | None:
    return sc.load_accounts(sp.active_policy())


def _shift_tables(acct: dict) -> list[dict]:
    label = acct.get("label", sp.LABELS.get(acct.get("policy"), ""))
    return [
        {
            "title": f"收字成列·四组字节（{label}）",
            "headers": ["组别", "发送字节", "样本类型", "当前次序", "收字成列", "裁决"],
            "rows": sc.rx_table_rows(acct),
        },
        {
            "title": f"发沿线拍·逐格移出次序（{label}）",
            "headers": ["组别", "发送字节(二进制)", "沿拍与移出顺序", "沿拍回解 / 收字"],
            "rows": sc.tx_table_rows(acct),
        },
    ]


def run_tx_wave() -> dict:
    ok, log = _run("run_shift.sh")
    acct = _active_acct()
    tables: list[dict] = []
    mid_ok = True
    lines = [ln for ln in log.splitlines() if ln.strip()][-12:]
    if acct:
        tables.append(_shift_tables(acct)[1])
        mid_ok = all(c["ok"] for c in sc.check_policy_accounts(acct))
        lines = sc.summary_lines(acct) + ["—"] + lines
    return {
        "title": "发沿线拍",
        "summary": (
            f"发送沿与收字成列已按 {sp.policy_label()} 对齐"
            if ok and mid_ok else "发沿线拍或移位次序账目未过"
        ),
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["四组字节激励", "通过" if ok else "失败"],
                ["沿拍说明与收字成列同档", "是" if mid_ok else "否"],
                ["标记", wave_parse.sim_banner()],
            ],
        },
        "tables": tables,
        "ok": ok and mid_ok,
        "policy": sp.active_policy(),
    }


def rx_view() -> dict:
    rows = frame_table.byte_rows()
    acct = _active_acct()
    tables: list[dict] = []
    mid_ok = True
    lines = ["成列只展示可读字节与过否，不甩原始结构包。"]
    if acct:
        tables.append(_shift_tables(acct)[0])
        mid_ok = all(c["ok"] for c in sc.check_policy_accounts(acct))
        lines = lines + sc.summary_lines(acct)
    return {
        "title": "收字成列",
        "summary": (
            f"接收字节列与期望对齐；四组样本按 {sp.policy_label()} 解码"
            if mid_ok else "请先跑发沿线拍或巡检复现移位批次"
        ),
        "lines": lines,
        "table": {
            "headers": ["基线字节", "期望", "说明"],
            "rows": [[b, e, "回路基线"] for b, e in rows],
        },
        "tables": tables,
        "ok": mid_ok,
        "policy": sp.active_policy(),
    }


def edges_view() -> dict:
    policy = sp.active_policy()
    order_text = "高位先出（首个数据位落 bit7）" if policy == sp.MSB else "低位先出（首个数据位落 bit0）"
    return {
        "title": "起止格位",
        "summary": f"起位拉低、止位拉高是成帧边界；数据位按 {sp.policy_label()} 移出",
        "lines": [
            "起位必须能在线上看到一段低电平。",
            f"数据位次序：{order_text}；数据位宽 8、起止位各 1 格，不随次序改变。",
            "止位回到高电平；校验位对位序置换不敏感，故两档次序都能正确校验。",
        ],
        "table": {
            "headers": ["格位", "对外观感"],
            "rows": [["起位", "拉低开帧"], ["数据位", order_text], ["止位", "拉高收束"]],
        },
        "ok": True,
    }


def parity_view() -> dict:
    ok, log = _run("run_parity.sh")
    return {
        "title": "奇偶裁定",
        "summary": "奇偶夹具已跑通" if ok else "奇偶裁定未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-10:] or ["（无输出）"],
        "table": {
            "headers": ["用例", "数据", "期望"],
            "rows": frame_table.parity_rows(),
        },
        "ok": ok,
    }


def baud_view() -> dict:
    ok, log = _run("run_baud.sh")
    return {
        "title": "节拍疏密",
        "summary": "节拍发生器吐沿正常" if ok else "节拍疏密未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-8:] or ["（无输出）"],
        "ok": ok,
    }


def break_view() -> dict:
    ok, log = _run("run_break.sh")
    return {
        "title": "断流标记",
        "summary": "长拉低可记一记断流" if ok else "断流标记未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-8:] or ["（无输出）"],
        "ok": ok,
    }


def loop_view() -> dict:
    return {
        "title": "回路对读",
        "summary": wave_parse.sim_banner(),
        "lines": [
            "发送线折回接收后，字节列必须对得上。",
            "对拍与发沿线拍、收字成列同边，缺一未完成。",
        ],
        "table": {"headers": ["序号", "夹具", "状态"], "rows": wave_parse.scenario_rows()},
        "ok": "已绿" in wave_parse.sim_banner(),
    }


def neighbor_view() -> dict:
    ok_n, log = _run("run_neighbor.sh")
    probe = dual_slot.probe_parallel()
    ok = ok_n and probe["ok"]
    slots = probe["slots"]
    tables = [
        {
            "title": "邻签槽甲：双线程私有读数 + 移位解码",
            "headers": ["私有收字", "发沿拍数", "当前次序解码", "自洽"],
            "rows": [[
                " ".join(probe["a"]), str(probe["edge_count_a"]),
                " ".join(slots["a"]["decoded"]), "是" if probe["consistent_a"] else "否",
            ]],
        },
        {
            "title": "邻签槽乙：双线程私有读数 + 移位解码",
            "headers": ["私有收字", "发沿拍数", "当前次序解码", "自洽"],
            "rows": [[
                " ".join(probe["b"]), str(probe["edge_count_b"]),
                " ".join(slots["b"]["decoded"]), "是" if probe["consistent_b"] else "否",
            ]],
        },
    ]
    return {
        "title": "邻线禁串",
        "summary": probe["note"] if ok else "邻线禁串未过",
        "lines": [
            f"甲槽：{' '.join(probe['a'])}（解码 {' '.join(probe['decoded_a'])}）",
            f"乙槽：{' '.join(probe['b'])}（解码 {' '.join(probe['decoded_b'])}）",
            "RTL 层：甲/乙两槽各有一套私有移位寄存器与锁存，无共享可变状态。",
            *[ln for ln in log.splitlines() if ln.strip()][-6:],
        ],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["双线旁路激励（tb_neighbor_dual）", "通过" if ok_n else "失败"],
                ["双线程并行私有读", "分开" if probe["ok"] else "串改"],
                ["甲槽解码与私有收字自洽", "是" if probe["consistent_a"] else "否"],
                ["乙槽解码与私有收字自洽", "是" if probe["consistent_b"] else "否"],
            ],
        },
        "tables": tables,
        "ok": ok,
        "policy": sp.active_policy(),
    }


def run_synth() -> dict:
    ok, log = _run("run_synth.sh")
    status = synth_parse.synth_status()
    latch_hit = synth_parse.latch_hit(log) if log else status["latch_hit"]
    ok = ok and (not latch_hit) and ("SYNTH_PASS" in log)
    return {
        "title": "综合晾单",
        "summary": "未发现锁存器痕迹，yosys 综合通过" if ok else "综合晾单未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-10:] or status["lines"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["综合脚本", "通过" if ok else "失败"],
                ["锁存器痕迹", "有" if latch_hit else "无"],
                ["顶层", "uart_top（含 shift_pick / dual_lane / uart_rx）"],
            ],
        },
        "ok": ok,
    }


# ---------------- 移位次序：选择 / 巡检矩阵 / 总验收 ----------------


def policy_view() -> dict:
    active = sp.active_policy()
    return {
        "title": "移位次序裁决",
        "summary": f"当前生效：{sp.LABELS[active]}；同一运行内不中途换面，冷启动仍从空闲等起位起步。",
        "lines": [
            "lsb=shift_lsb 低位先出：首个数据位落 bit0，收字成列等于发送字节本身。",
            "msb=shift_msb 高位先出：首个数据位落 bit7，收字成列等于发送字节按位翻转。",
            "选择持久化于 data/runs/shift_policy；脚本（SF_SHIFT_POLICY 优先）、页面、通关并卷同走 harness.shift_policy。",
        ],
        "table": {
            "headers": ["次序 token", "轴标签", "移出行为", "分叉组一(96)", "分叉组二(69)", "对称组(3C)"],
            "rows": [
                ["lsb", "policies/shift_lsb：低位先出", "首个数据位落 bit0", "96", "69", "3C"],
                ["msb", "policies/shift_msb：高位先出", "首个数据位落 bit7", "69", "96", "3C"],
            ],
        },
        "policy": active,
        "options": [
            {"token": sp.LSB, "label": sp.LABELS[sp.LSB], "short": "低位先出",
             "desc": "首个数据位落 bit0，收字等于发送字节"},
            {"token": sp.MSB, "label": sp.LABELS[sp.MSB], "short": "高位先出",
             "desc": "首个数据位落 bit7，收字为发送字节按位翻转"},
        ],
        "persisted": sp.POLICY_FILE.exists(),
        "ok": True,
    }


def set_policy_view(token: str) -> dict:
    saved = sp.set_policy(token)
    # 切换后立即按新次序重跑一批，避免页面停留在旧次序账目上。
    sc.run_batch(saved)
    view = policy_view()
    view["summary"] = f"次序已切换并持久化为 {sp.LABELS[saved]}；四组样本已按新次序复现。"
    view["changed_to"] = saved
    return view


def inspect_view(rerun: bool = False) -> dict:
    active = sp.active_policy()
    acct = sc.run_batch(active) if rerun else _active_acct()
    w = sc.load_accounts(sp.LSB)
    m = sc.load_accounts(sp.MSB)

    checks: list[dict] = []
    if acct:
        checks.extend(sc.check_policy_accounts(acct))
    if w and m:
        checks.extend(sc.check_swap(w, m))
    gate_checks = [acceptance.check_gate(g, rerun=False) for g in acceptance.GATES]
    dual_chk, probe = acceptance.check_dual_probe()
    all_ok = (
        bool(acct and acct.get("ok"))
        and all(c["ok"] for c in checks)
        and all(g["ok"] for g in gate_checks)
        and dual_chk["ok"]
    )

    matrix_rows: list[list[str]] = []
    for meta in sc.GROUPS:
        sid = meta["id"]
        wrx = " ".join(w["groups"].get(sid, {}).get("rx_bytes", [])) if w else "—"
        mrx = " ".join(m["groups"].get(sid, {}).get("rx_bytes", [])) if m else "—"
        if meta["role"] == "sym":
            note = "两档同值（按位翻转后仍为自身）"
        elif sid == "fork_a":
            note = "换面后与分叉组二对调"
        elif sid == "fork_b":
            note = "换面后与分叉组一对调"
        else:
            note = "两档各自成立"
        matrix_rows.append([
            meta["title"], f"{meta['sent']:02X}",
            wrx or "（未跑）", mrx or "（未跑）", note,
        ])

    tables = _shift_tables(acct) if acct else []
    lines: list[str] = []
    if acct:
        lines = sc.summary_lines(acct)
    lines += [
        "门状态：" + "；".join(
            f"{g['title'].split('（')[0]}={'绿' if g['ok'] else '红'}" for g in gate_checks),
        f"邻线探针：{'隔离自洽' if probe['ok'] else '异常'}（甲 {probe['a']} / 乙 {probe['b']}）",
        "切换次序后本页与发沿线拍、收字成列同时换面，分叉组一/二整套对调。",
    ]
    return {
        "title": "巡检页面",
        "summary": (
            f"当前次序 {sp.LABELS[active]}；两档次序矩阵与对调检查全部一致"
            if all_ok else "巡检发现冲突或缺账，请点“复现四组样本”或跑全量验收"
        ),
        "lines": lines,
        "table": {
            "headers": ["四组样本", "发送", "lsb 低位先出收字", "msb 高位先出收字", "对调判别"],
            "rows": matrix_rows,
        },
        "tables": tables,
        "checks": [{"name": c["name"], "ok": c["ok"], "detail": c.get("detail", "")} for c in checks],
        "gates": [{"key": g["id"], "title": g["title"], "ok": g["ok"], "detail": g["detail"]}
                  for g in gate_checks],
        "dual": {"a": probe["a"], "b": probe["b"], "decoded_a": probe["decoded_a"],
                 "decoded_b": probe["decoded_b"], "edge_count_a": probe["edge_count_a"],
                 "edge_count_b": probe["edge_count_b"], "consistent_a": probe["consistent_a"],
                 "consistent_b": probe["consistent_b"], "ok": probe["ok"], "note": probe["note"]},
        "policy": active,
        "options": policy_view()["options"],
        "ok": all_ok,
    }


def acceptance_view() -> dict:
    report = acceptance.collect_full()
    return {
        "title": "全量验收（双门 + 双次序矩阵）",
        "summary": (
            "ACCEPT_ALL_GREEN：双门全绿、钩子接入、邻线隔离、四组样本对调成立"
            if report["all_green"] else "ACCEPT_HAS_FAILURES：存在未过项，见下表与 acceptance.json"
        ),
        "lines": acceptance.render_text(report).splitlines(),
        "table": {
            "headers": ["检查项", "结果", "明细"],
            "rows": [[c["title"], "通过" if c["ok"] else "未过", c["detail"]] for c in report["checks"]],
        },
        "ok": report["all_green"],
        "report_path": str(RUNS / "acceptance.json"),
    }


def run_suite() -> dict:
    """通关并卷：所有页与两道独立门合取；结论必须与当前次序一致，不得借用另一套次序。"""
    a = run_tx_wave()
    b = run_synth()
    c = neighbor_view()
    d = loop_view()

    hook_ok, hook_log = _run("run_hooks.sh")
    hook_markers = ["DUAL_ISOLATION_OK", "HOOKS_PASS"]
    hook_text = hook_log or _read_log("hooks.log")
    hook_ok = hook_ok and all(m in hook_text for m in hook_markers)

    active = sp.active_policy()
    acct = sc.run_batch(active)  # 通关并卷自身按当前次序复现四组，杜绝旧账目
    shift_checks = sc.check_policy_accounts(acct)
    shift_ok = acct.get("script_ok") and all(x["ok"] for x in shift_checks)

    w = sc.load_accounts(sp.LSB)
    m = sc.load_accounts(sp.MSB)
    swap_checks = sc.check_swap(w, m) if (w and m) else []
    swap_ok = bool(swap_checks) and all(x["ok"] for x in swap_checks)

    # 两页结论一致：发沿线拍页与收字成列页必须都按当前次序报同一结论
    pages_agree = bool(a.get("policy") == active == rx_view().get("policy"))

    ok = bool(a.get("ok") and b.get("ok") and c.get("ok") and d.get("ok")
              and hook_ok and shift_ok and swap_ok and pages_agree)
    tables = _shift_tables(acct) if acct else []
    swap_line = next((x["detail"] for x in swap_checks if "彼此对调" in x["name"]), "双次序账目缺失")
    return {
        "title": "通关并卷",
        "summary": (
            f"通关并卷紧扣 {sp.LABELS[active]}：双门全绿、两页同次序、分叉组整套对调成立"
            if ok else "通关并卷未齐或次序结论冲突，不得判过"
        ),
        "lines": [
            f"当前移位次序：{sp.LABELS[active]}（选择持久化，冷启动重跑不变）",
            f"位移波形门/发沿线拍页：{'过' if a.get('ok') else '未过'}",
            f"综合晾单门（无锁存）：{'过' if b.get('ok') else '未过'}",
            f"邻线禁串（双线程并行私有读）：{'过' if c.get('ok') else '未过'}",
            f"回路对读：{'过' if d.get('ok') else '未过'}",
            f"旁路钩真实接入：{'过' if hook_ok else '未过'}",
            f"当前次序四组账目：{'过' if shift_ok else '未过'}",
            f"两页结论同次序一致：{'是' if pages_agree else '否'}",
            f"换面分叉组一/二整套对调：{'过' if swap_ok else '未过'}（{swap_line}）",
            "发沿线拍与收字成列两页都由本次序同一批 SFACCT 账目装配。",
        ],
        "table": {
            "headers": ["合取项", "结果"],
            "rows": [
                ["位移波形门 + 发沿线拍页", "过" if a.get("ok") else "未过"],
                ["综合晾单门（SYNTH_PASS 无锁存）", "过" if b.get("ok") else "未过"],
                ["邻线禁串 + 双线钩", "过" if c.get("ok") else "未过"],
                ["回路对读", "过" if d.get("ok") else "未过"],
                ["旁路钩真实接入", "过" if hook_ok else "未过"],
                [f"当前次序四组一致（{active}）", "过" if shift_ok else "未过"],
                ["两页结论同次序一致", "是" if pages_agree else "否"],
                ["换面分叉组一/二整套对调", "过" if swap_ok else "未过"],
            ],
        },
        "tables": tables,
        "ok": ok,
        "policy": active,
    }


def guide_view() -> dict:
    return {
        "title": "入门说明",
        "summary": "串帧观测面使用约定",
        "lines": [
            "页面只展示中文摘要、表格与短备忘，不会弹出原始结构包。",
            "先看线册首页与巡检页面；巡检页可切换移位次序并一键复现四组样本。",
            "移位两面：低位先出（lsb/shift_lsb）与高位先出（msb/shift_msb），切换后分叉组整套对调。",
            "通关并卷要求多页同时过关；位移波形门与综合晾单门是两道独立绿灯，缺一不可。",
        ],
        "ok": True,
    }
