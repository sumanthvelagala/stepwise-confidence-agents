"""
Visualize step graph with temporal + NLI-hard edges only.
Matches exactly the edge structure used in GCN+NLI (09_gcn_nli_hard_edges).

Usage:
    python visualize_gcn_graph.py          # task 1, pass+fail side by side
    python visualize_gcn_graph.py --task 9
"""
import argparse, json, sys, os, textwrap
sys.path.insert(0, '.')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch
from collections import defaultdict, deque

from gibs.graph.step_graph import build_step_graph

NLI_THRESHOLD = 0.3
WRAP_W   = 28
NW       = 2.4
NH_LINE  = 0.28
NH_MIN   = 0.55
PAD      = 0.25
COL_GAP  = 3.4
FONT_SZ  = 7.0
COL = {'message': '#dce8f7', 'tool': '#fff5e0', 'user': '#e0e0e0', 'error': '#fde8e8'}
COL_TEXT = {'message': '#111', 'tool': '#111', 'user': '#111', 'error': '#c0392b'}
BG = 'white'
EDGE_TEMPORAL = '#555'
EDGE_NLI = '#555'


def wrap_label(text):
    return '\n'.join(textwrap.wrap(text, width=WRAP_W))


def node_height(label):
    return max(NH_MIN, (label.count('\n') + 1) * NH_LINE + 0.18)


def build_nli_hard_edges(agent_steps, nli_sim):
    """For each step j, find best earlier step i by NLI(result_i -> op_j), keep if >= threshold."""
    edges = []
    n = len(agent_steps)
    for j in range(1, n):
        op_j = agent_steps[j].get('op_text') or ''
        scores = []
        for i in range(j):
            res_i = agent_steps[i].get('result_text') or ''
            score = nli_sim(res_i, op_j) if res_i else 0.0
            scores.append((score, i))
        best_score, best_i = max(scores)
        if best_score >= NLI_THRESHOLD:
            edges.append((agent_steps[best_i]['id'], agent_steps[j]['id']))
    return edges


def parse_graph(sim, task):
    g = build_step_graph(sim, info, task)
    nodes_raw = sorted(g['nodes'], key=lambda n: n.get('step_index', 999))

    ri = sim.get('reward_info') or {}
    incorrect_names = {a['action']['name'] for a in (ri.get('action_checks') or []) if not a.get('action_match')}

    nodes = []
    for n in nodes_raw:
        kind = n.get('kind', 'user_turn')
        k = 'user' if kind == 'user_turn' else ('message' if kind == 'message' else 'tool')
        op     = (n.get('op_text') or '').replace('\n', ' ')
        result = (n.get('result_text') or '').replace('\n', ' ')
        if k == 'tool':
            name = op.replace('Call ', '').split(' with ')[0]
            args = op.split(' with ')[-1] if ' with ' in op else ''
            lbl  = wrap_label(f"{name}  {args}") if args else name
            err  = name in incorrect_names
        else:
            lbl = wrap_label(result or op)
            err = False
        nodes.append({'id': n['id'], 'kind': k, 'label': lbl,
                      'op_text': n.get('op_text') or '',
                      'result_text': n.get('result_text') or '',
                      'step': n.get('step_index', 0), 'err': err})

    # Temporal edges
    temporal = [(e['source'], e['target']) for e in g['edges'] if e['type'] == 'temporal']

    # Data dependency edges
    dep_edges = [(e['source'], e['target']) for e in g['edges'] if e['type'] == 'data_dependency']

    return nodes, temporal, dep_edges


def topo_sort(nodes, temp_edges):
    by_id    = {n['id']: n for n in nodes}
    children = defaultdict(list)
    in_deg   = {n['id']: 0 for n in nodes}
    for s, t in temp_edges:
        if s in in_deg and t in in_deg:
            children[s].append(t)
            in_deg[t] += 1
    queue = deque(nid for nid, d in in_deg.items() if d == 0)
    order = []
    while queue:
        nid = queue.popleft()
        order.append(nid)
        for child in sorted(children[nid]):
            in_deg[child] -= 1
            if in_deg[child] == 0:
                queue.append(child)
    seen = set(order)
    for n in nodes:
        if n['id'] not in seen:
            order.append(n['id'])
    return [by_id[nid] for nid in order]


def compute_positions(nodes):
    pos = {}
    y = 0.0
    for n in nodes:
        nh = node_height(n['label'])
        y -= nh / 2 + PAD / 2
        pos[n['id']] = (COL_GAP if n['kind'] == 'tool' else 0.0, y)
        y -= nh / 2 + PAD / 2
    return pos


def draw_side(ax, nodes, temporal, nli_edges, title, title_color):
    ordered = topo_sort(nodes, temporal)
    pos     = compute_positions(ordered)

    all_y  = [p[1] for p in pos.values()]
    min_y  = min(all_y) - max(node_height(n['label']) for n in nodes) / 2 - 0.3
    ax.set_xlim(-NW/2 - 0.3, COL_GAP + NW/2 + 0.3)
    ax.set_ylim(min_y, 0.8)
    ax.set_aspect('equal')
    ax.set_facecolor(BG)
    ax.axis('off')
    ax.set_title(title, fontsize=11, fontweight='bold', color=title_color, pad=10)

    # Temporal edges (grey)
    for s, t in temporal:
        if s not in pos or t not in pos: continue
        ax.annotate('', xy=pos[t], xytext=pos[s],
                    arrowprops=dict(arrowstyle='->', color=EDGE_TEMPORAL, lw=0.9), zorder=1)

    # NLI-hard edges (cyan dashed)
    for s, t in nli_edges:
        if s not in pos or t not in pos: continue
        ax.annotate('', xy=pos[t], xytext=pos[s],
                    arrowprops=dict(arrowstyle='->', color=EDGE_NLI, lw=1.5,
                                   linestyle='dashed', connectionstyle='arc3,rad=0.3'),
                    zorder=2)

    # Nodes
    for n in nodes:
        x, y = pos[n['id']]
        nh    = node_height(n['label'])
        kind_key = 'error' if n['err'] else n['kind']
        color = COL[kind_key]
        tcolor = COL_TEXT[kind_key]
        rect = FancyBboxPatch((x - NW/2, y - nh/2), NW, nh,
                               boxstyle='round,pad=0.04',
                               facecolor=color, edgecolor='#333',
                               linewidth=0.8, zorder=3)
        ax.add_patch(rect)
        ax.text(x, y, n['label'], ha='center', va='center',
                fontsize=FONT_SZ, color=tcolor, fontweight='bold',
                linespacing=1.3, zorder=4)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--task', type=int, default=1)
    parser.add_argument('--results', default='results/free_asu/main-qwen38-27b-serial-none/results.json')
    parser.add_argument('--out', default='/tmp/gibs_graphs/task{task}_gcn.png')
    args = parser.parse_args()

    print('Loading results...')
    data = json.load(open(args.results))
    global info
    info = data['info']

    task = next(t for t in data['tasks'] if int(t['id']) == args.task)
    ps   = next(s for s in data['simulations']
                if int(s['task_id']) == args.task and (s.get('reward_info') or {}).get('reward') == 1.0)
    fs   = next((s for s in data['simulations']
                 if int(s['task_id']) == args.task and (s.get('reward_info') or {}).get('reward') == 0.0), None)

    print('Building pass graph...')
    pn, pt, pdep = parse_graph(ps, task)

    has_fail = fs is not None
    if has_fail:
        print('Building fail graph...')
        fn, ft, fdep = parse_graph(fs, task)

    ncols = 2 if has_fail else 1
    def total_height(nodes): return sum(node_height(n['label']) + PAD for n in nodes)
    fig_w = 14 if has_fail else 7
    data_h = max(total_height(pn), total_height(fn) if has_fail else 0)
    fig_h  = min(data_h * (fig_w / ncols) / (COL_GAP + NW + 0.6) + 2.5, 40)

    fig, axes = plt.subplots(1, ncols, figsize=(fig_w, fig_h))
    if ncols == 1: axes = [axes]
    fig.patch.set_facecolor(BG)

    draw_side(axes[0], pn, pt, pdep, 'PASS', '#27ae60')
    if has_fail:
        draw_side(axes[1], fn, ft, fdep, 'FAIL', '#c0392b')

    legend_handles = [
        mpatches.Patch(facecolor='#dce8f7', edgecolor='#333', label='Agent message'),
        mpatches.Patch(facecolor='#fff5e0', edgecolor='#333', label='Tool call'),
        mpatches.Patch(facecolor='#e0e0e0', edgecolor='#333', label='User turn'),
        mpatches.Patch(facecolor='#fde8e8', edgecolor='#333', label='Incorrect tool'),
        plt.Line2D([0],[0], color=EDGE_TEMPORAL, lw=1.5,           label='Temporal edge'),
        plt.Line2D([0],[0], color=EDGE_NLI, lw=1.8, ls='--', label='Data dependency edge'),
    ]
    fig.legend(handles=legend_handles, loc='lower center', ncol=6, fontsize=8,
               frameon=True, facecolor='white', labelcolor='#111', edgecolor='#aaa',
               bbox_to_anchor=(0.5, 0.0))
    fig.suptitle(f'Task {args.task} — Step Graph (temporal + data dependency edges)',
                 fontsize=13, fontweight='bold', color='#111', y=1.01)
    plt.tight_layout(rect=[0, 0.05, 1, 1])

    out = args.out.format(task=args.task)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    plt.savefig(out, dpi=150, bbox_inches='tight', facecolor=BG)
    print(f'Saved → {out}')
