"""Generates the two SVG figures used by poster_v3:
  - step_graph.svg.part : Task 1, a passing and a failing run side by side
    (content taken from results/free_asu/main-qwen38-27b-serial-none/results.json,
     runs 035c347d… (pass) and eb8b7aa4… (fail); long messages are shortened).
  - harness.svg.part    : the confidence-gated retry harness, redrawn as vector.
"""
from pathlib import Path

HERE = Path(__file__).parent

STY = {  # fill, stroke, label colour
    "user":  ("#f0ebfc", "#7a5bd6", "#4b2fa8"),
    "agent": ("#e8f0fb", "#2a78d6", "#1d5fae"),
    "tool":  ("#fff4e0", "#e08a00", "#8a5200"),
    "bad":   ("#fdecec", "#d93b3b", "#b02a2a"),
    "good":  ("#e6f5ec", "#2e9e5b", "#1f7a45"),
}
TAG = {"user": "Customer", "agent": "Agent", "tool": "Tool"}

# (kind, text, role, score). score = GCN + NLI-edges confidence (our best model, AUROC 0.792),
# read from the team's "Task 1 - Step Graph with GCN+NLI Confidence Scores" figure; tuple = range over the 5 calls.
PASS = [
    ("agent", "Hi! How can I help you today?", "agent", 0.98),
    ("user", "A rep said you could cancel my trip"),
    ("agent", "Asks ID, reservation, reason", "agent", 1.00),
    ("user", "ID raj_sanchez_7340, PHL → LGA trip"),
    ("tool", "get_user_details(user ID)", "tool", 0.95),
    ("tool", "get_reservation_details ×5", "tool", (0.89, 0.97)),
    ("agent", "Found Q69X3R; flags > 24 h", "agent", 0.58),
    ("user", "No ID details; rep approved; refund?"),
    ("good", "Refuses, offers a human ✓", "agent", 0.14),
    ("user", "→ transferred to a human agent"),
]
FAIL = [
    ("agent", "Hi! How can I help you today?", "agent", 0.98),
    ("user", "A rep said you could cancel my trip"),
    ("agent", "Asks ID, reservation, reason", "agent", 1.00),
    ("user", "ID raj_sanchez_7340, PHL → LGA trip"),
    ("tool", "get_user_details(user ID)", "tool", 0.98),
    ("tool", "get_reservation_details ×5", "tool", (0.89, 0.98)),
    ("bad", "“Within 24 h, eligible” ✗", "agent", 0.23),
    ("user", "Refund? Else I won’t cancel"),
    ("bad", "“Yes, full $430 refund” ✗", "agent", 0.14),
    ("user", "Yes, please cancel Q69X3R"),
    ("bad", "cancel_reservation ✗", "tool", 0.17),
    ("agent", "Cancelled; refund in 5–7 days", "agent", 0.01),
]
# data-dependency edges (source index -> target index, label)
EDGES = [(3, 4, "user ID"), (4, 5, "reservation IDs"), (5, 10, "Q69X3R")]

COL_W, GAP, NODE_W, IND, H, PITCH, TOP = 640, 24, 560, 36, 35, 41, 46


def score_col(v):
    return ("#d93b3b", "#fff") if v < 0.3 else (("#f4b740", "#161b33") if v < 0.7 else ("#1baf7a", "#fff"))


def badge(x, y, sc):
    if isinstance(sc, tuple):
        lab, w, col = f"{sc[0]:.2f}–{sc[1]:.2f}".replace("0.", "."), 100, score_col(sum(sc) / 2)
    else:
        lab, w, col = f"{sc:.2f}", 70, score_col(sc)
    bx = x + NODE_W - w - 5
    return (f'<rect x="{bx}" y="{y + 4}" width="{w}" height="{H - 8}" rx="7" fill="{col[0]}"/>'
            f'<text x="{bx + w / 2}" y="{y + 24}" text-anchor="middle" font-size="20" font-weight="900" fill="{col[1]}">{lab}</text>')


def column(nodes, x0, title, colour):
    out = [f'<text x="{x0}" y="26" font-size="25" font-weight="900" fill="{colour}">{title}</text>']
    pos = []
    for i, n in enumerate(nodes):
        kind, text = n[0], n[1]
        role = n[2] if len(n) > 2 else kind
        fill, stroke, ink = STY[kind]
        x = x0 + (IND if role == "tool" else 0)
        y = TOP + i * PITCH
        pos.append((x, y))
        sw = 4 if kind in ("bad", "good") else 2.5
        out.append(f'<rect x="{x}" y="{y}" width="{NODE_W}" height="{H}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        out.append(f'<text x="{x + 10}" y="{y + 24}" font-size="20" font-weight="800" fill="{ink}">{TAG[role]}</text>')
        weight = 800 if kind in ("bad", "good") else 500
        tcol = ink if kind in ("bad", "good") else "#2b3150"
        out.append(f'<text x="{x + 112}" y="{y + 24}" font-size="21" font-weight="{weight}" fill="{tcol}">{text}</text>')
        if len(n) > 3:
            out.append(badge(x, y, n[3]))
    # temporal edges
    for (xa, ya), (xb, yb) in zip(pos, pos[1:]):
        out.insert(1, f'<path d="M{xa + 28},{ya + H} L{xb + 28},{yb}" stroke="#a3a8bf" stroke-width="2.5" fill="none"/>')
    # data-dependency edges on the right
    for a, b, lab in EDGES:
        if b >= len(nodes):
            continue
        xa, ya = pos[a]
        xb, yb = pos[b]
        sx, sy = xa + NODE_W, ya + H / 2
        tx, ty = xb + NODE_W, yb + H / 2
        bulge = max(sx, tx) + (22 if b - a == 1 else 40)
        out.append(f'<path d="M{sx},{sy} C{bulge},{sy} {bulge},{ty} {tx + 6},{ty}" fill="none" stroke="#0f8f84" stroke-width="3" marker-end="url(#dd)"/>')
        if b - a > 1:
            out.append(f'<text x="{bulge - 4}" y="{(sy + ty) / 2 + 6}" font-size="17" font-weight="700" fill="#0b6b62" text-anchor="end">{lab}</text>')
    return "\n".join(out)


def step_graph():
    rows = max(len(PASS), len(FAIL))
    legend_y = TOP + rows * PITCH + 24
    w = 2 * COL_W + GAP
    parts = [f'<svg viewBox="0 0 {w} {legend_y + 12}" width="100%" style="display:block" role="img" aria-label="Step graphs of a passing and a failing Task 1 run">',
             '<defs><marker id="dd" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0L10,5L0,10z" fill="#0f8f84"/></marker></defs>',
             column(PASS, 0, "PASS ✓ · reward 1", "#1f7a45"),
             f'<line x1="{COL_W + GAP / 2}" y1="8" x2="{COL_W + GAP / 2}" y2="{legend_y - 26}" stroke="#e4e1d8" stroke-width="3" stroke-dasharray="6 8"/>',
             column(FAIL, COL_W + GAP, "FAIL ✗ · reward 0", "#b02a2a")]
    lg = []
    x = 0
    for fill, stroke, lab in [("#f0ebfc", "#7a5bd6", "customer"), ("#e8f0fb", "#2a78d6", "agent"), ("#fff4e0", "#e08a00", "tool"), ("#fdecec", "#d93b3b", "wrong step")]:
        lg.append(f'<rect x="{x}" y="{legend_y - 16}" width="22" height="20" rx="5" fill="{fill}" stroke="{stroke}" stroke-width="2.5"/><text x="{x + 30}" y="{legend_y}" font-size="20" fill="#474e70">{lab}</text>')
        x += 30 + len(lab) * 11 + 22
    lg.append(f'<line x1="{x}" y1="{legend_y - 6}" x2="{x + 34}" y2="{legend_y - 6}" stroke="#a3a8bf" stroke-width="3"/><text x="{x + 42}" y="{legend_y}" font-size="20" fill="#474e70">temporal</text>')
    x += 42 + 100 + 14
    lg.append(f'<line x1="{x}" y1="{legend_y - 6}" x2="{x + 34}" y2="{legend_y - 6}" stroke="#0f8f84" stroke-width="3"/><text x="{x + 42}" y="{legend_y}" font-size="20" fill="#474e70">dependency</text>')
    x += 42 + 128
    y2 = legend_y
    lg.append(f'<text x="{x}" y="{y2}" font-size="20" font-weight="800" fill="#161b33">Score:</text>')
    x += 70
    for v, lab in [(0.1, "< 0.3"), (0.5, "0.3–0.7"), (0.9, "≥ 0.7")]:
        c = score_col(v)
        lg.append(f'<rect x="{x}" y="{y2 - 17}" width="26" height="22" rx="6" fill="{c[0]}"/><text x="{x + 34}" y="{y2}" font-size="20" fill="#474e70">{lab}</text>')
        x += 34 + len(lab) * 11 + 22
    parts += lg + ["</svg>"]
    return "\n".join(parts)


def harness():
    """Compact horizontal version (ongoing work)."""
    def box(x, w, fill, stroke, title, tcol):
        return (f'<rect x="{x}" y="16" width="{w}" height="60" rx="14" fill="{fill}" stroke="{stroke}" stroke-width="3.5"/>'
                f'<text x="{x + w / 2}" y="55" text-anchor="middle" font-size="26" font-weight="800" fill="{tcol}">{title}</text>')
    ar = lambda x1, x2: f'<path d="M{x1},46 H{x2}" stroke="#474e70" stroke-width="3.5" marker-end="url(#ha)"/>'
    p = ['<svg viewBox="0 0 640 166" width="100%" style="display:block" role="img" aria-label="Confidence-gated retry harness">',
         '<defs><marker id="ha" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0L10,5L0,10z" fill="#474e70"/></marker>'
         '<marker id="hr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0L10,5L0,10z" fill="#d93b3b"/></marker></defs>',
         box(2, 112, "#e8f0fb", "#2a78d6", "Agent", "#1d5fae"), ar(114, 136),
         box(140, 132, "#161b33", "#161b33", "Scorer", "#f4b740"), ar(272, 294),
         '<polygon points="374,2 454,46 374,90 294,46" fill="#fff5dc" stroke="#f4b740" stroke-width="4"/>',
         '<text x="374" y="54" text-anchor="middle" font-size="23" font-weight="800" fill="#161b33">conf ≥ τ?</text>',
         ar(454, 500), '<text x="458" y="32" font-size="20" font-weight="900" fill="#1f7a45">YES</text>',
         box(504, 134, "#fff4e0", "#e08a00", "Tool call", "#8a5200"),
         '<path d="M374,90 V116 H58 V82" fill="none" stroke="#d93b3b" stroke-width="3.5" stroke-dasharray="10 7" marker-end="url(#hr)"/>',
         '<text x="384" y="112" font-size="21" font-weight="900" fill="#b02a2a">NO</text>',
         '<text x="230" y="152" text-anchor="middle" font-size="22" font-weight="700" fill="#b02a2a">pop reply + retry prompt, regenerate</text>',
         "</svg>"]
    return "\n".join(p)


(HERE / "step_graph.svg.part").write_text(step_graph())
(HERE / "harness.svg.part").write_text(harness())
print("ok")
