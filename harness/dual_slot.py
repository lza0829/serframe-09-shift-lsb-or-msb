"""邻签通道：左右两槽各自私有的移位解码账目，用双线程并行读取确认彼此分开。

两槽的收字与发沿线拍都从 data/fixtures/slot_a_line / slot_b_line 的私有文件读取：
  bytes.txt     该槽私有收字（已解出的字节）
  tx_edges.txt  该槽私有发沿逐格电平（起位/d0..d7/parity/stop）

双线程并行读取的要求是“彼此分开、不得混成同一份”：
  - 两个线程各读自己的槽目录，不共享可变状态；
  - 两槽收字序列不相同、沿拍 token 序列不相同；
  - bytes.txt 是已经解出的私有收字（按低位先出次序的线上源字节），
    它本身不被任何一侧改写；当前次序下的解码结果由各自沿拍独立算出，
    必须等于“源字节按当前次序变换后的值”，从而确认解出的数据没有被串改。
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from harness import shift_policy as sp

FIX = Path(__file__).resolve().parents[1] / "data" / "fixtures"

_BEAT_RE = re.compile(
    r"beat=(?P<beat>\d+)\s+cell=(?P<cell>[A-Za-z_][A-Za-z0-9_]*)\s+"
    r"level=(?P<level>[01])\s+edge=(?P<edge>fall|rise|none)"
)


def _read_lines(path: Path) -> list[str]:
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _frames(edges: list[dict]) -> list[list[dict]]:
    frames: list[list[dict]] = []
    cur: list[dict] = []
    for e in edges:
        if e["cell"] == "start" and cur:
            frames.append(cur)
            cur = []
        cur.append(e)
    if cur:
        frames.append(cur)
    return frames


def _decode_edges(edges: list[dict], msb: int) -> list[str]:
    """把发沿线拍按帧回解成字节。次序由参数给出：0 低位先出，1 高位先出。"""
    out: list[str] = []
    for frame in _frames(edges):
        bits: dict[int, int] = {}
        parity = None
        stop = None
        for e in frame:
            m = re.fullmatch(r"d([0-7])", e["cell"])
            if m:
                bits[int(m.group(1))] = e["level"]
            elif e["cell"] == "parity":
                parity = e["level"]
            elif e["cell"] == "stop":
                stop = e["level"]
        if len(bits) == 8 and stop == 1:
            value = 0
            for i in range(8):
                if msb:
                    value |= bits[i] << (7 - i)
                else:
                    value |= bits[i] << i
            calc_par = bin(value).count("1") & 1
            # 奇偶对位序置换不敏感：两档解出的字节奇偶性相同，校验不变。
            if parity == calc_par:
                out.append(f"{value:02X}")
    return out


def _read_slot(name: str, msb: int) -> dict:
    """单槽私有读取：收字成列(bytes.txt) + 发沿线拍(tx_edges.txt)，各自独立解码。"""
    base = FIX / name
    byte_lines = [ln for ln in _read_lines(base / "bytes.txt")
                  if re.fullmatch(r"[0-9a-fA-F]{2}", ln)]
    edges = []
    for ln in _read_lines(base / "tx_edges.txt"):
        m = _BEAT_RE.search(ln)
        if m:
            edges.append({
                "beat": int(m.group("beat")),
                "cell": m.group("cell"),
                "level": int(m.group("level")),
                "edge": m.group("edge"),
            })
    decoded = _decode_edges(edges, msb)
    bytes_upper = [b.upper() for b in byte_lines]
    # 源字节是低位先出次序的线上值；当前次序的解码结果按同一规则变换。
    expected = [f"{_rev(int(b, 16)) if msb else int(b, 16):02X}" for b in bytes_upper]
    return {
        "name": name,
        "bytes": bytes_upper,
        "expected": expected,
        "edges": edges,
        "edge_tokens": [f"{e['beat']}:{e['cell']}:{e['level']}:{e['edge']}" for e in edges],
        "decoded": decoded,
        "consistent": decoded == expected and bool(bytes_upper) and bool(edges),
    }


def _rev(v: int) -> int:
    out = 0
    for i in range(8):
        out |= ((v >> i) & 1) << (7 - i)
    return out


def probe_parallel(policy: str | None = None) -> dict:
    """双线程各读一侧的收字与发沿；两侧私有解码结果必须彼此隔离且自洽。"""
    msb = sp.msb_flag(policy)
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_read_slot, "slot_a_line", msb)
        fb = pool.submit(_read_slot, "slot_b_line", msb)
        a, b = fa.result(), fb.result()

    bytes_leaked = a["bytes"] == b["bytes"]
    edges_leaked = a["edge_tokens"] == b["edge_tokens"]
    decoded_leaked = a["decoded"] == b["decoded"]
    ok = (
        bool(a["bytes"]) and bool(b["bytes"])
        and not bytes_leaked and not edges_leaked and not decoded_leaked
        and a["consistent"] and b["consistent"]
    )
    if ok:
        note = "两槽收字与移位解码双线程私有读数分开"
    elif bytes_leaked or edges_leaked or decoded_leaked:
        note = "两槽私有账目相同，疑邻线串改"
    else:
        note = "邻槽发沿与收字不能自洽，私有读数残缺"
    return {
        "a": a["bytes"],
        "b": b["bytes"],
        "expected_a": a["expected"],
        "expected_b": b["expected"],
        "decoded_a": a["decoded"],
        "decoded_b": b["decoded"],
        "edge_count_a": len(a["edges"]),
        "edge_count_b": len(b["edges"]),
        "consistent_a": a["consistent"],
        "consistent_b": b["consistent"],
        "ok": ok,
        "note": note,
        "policy_msb": msb,
        "slots": {"a": a, "b": b},
    }
