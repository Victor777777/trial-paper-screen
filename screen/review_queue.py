"""Build the review queue: every candidate the automated matchers want a pair of eyes on, with the composite
image to look at and the exact question to answer. Claude Code (or a person) reads each composite and records
a verdict with review_record.py. Items already judged are left out, so the queue can be rebuilt any time.

Sources, in this order:
  matches  two panels sharing an image region (priority 1 = both photo-like, 2 = one of them,
           3 = both plot-like and kept only when the geometric match is strong)
  clones   one panel with a region repeated inside it
  km       the same survival-curve step pattern in two places (vector drawing)
  plots    repeated curve ink in raster plots
  blots    gel splice lines and bands that look like the same image
Output: data/review/queue.json
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import judge  # noqa: E402  (prompts and metadata helpers)


def done_keys(path):
    s = set()
    if os.path.exists(path):
        for line in open(path):
            try:
                s.add(json.loads(line)['key'])
            except Exception:
                pass
    return s


def load(path):
    return json.load(open(path)) if os.path.exists(path) else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--max-priority', type=int, default=2)
    ap.add_argument('--p3-min-inliers', type=int, default=80)
    ap.add_argument('--max-items', type=int, default=0, help='cap the queue (0 = everything)')
    a = ap.parse_args()
    D = a.data
    metas = judge.load_metas(D)
    Q = []

    def pair_items(kind, sub):
        vpath = os.path.join(D, sub, 'verdicts.jsonl')
        done = done_keys(vpath)
        for c in load(os.path.join(D, sub, 'candidates.json')):
            pr = c.get('priority', 1)
            if pr > a.max_priority and not (pr == 3 and c['inliers'] >= a.p3_min_inliers):
                continue
            key = f"{c['a']}|{c['b']}"
            if key in done or not os.path.exists(c['composite']):
                continue
            pa, ya, la, ca = judge.fig_info(metas, c['a'])
            pb, yb, lb, cb = judge.fig_info(metas, c['b'])
            prompt = judge.PAIR_PROMPT.format(pa=pa, ya=ya, la=la, ca=ca, pb=pb, yb=yb, lb=lb, cb=cb, inl=c['inliers'], var=c['variant'], scale=c['scale'], rot=c['rot'], same='yes' if c['same_paper'] else 'no')
            Q.append({'kind': kind, 'key': key, 'composite': c['composite'], 'prompt': prompt, 'verdict_file': vpath, 'answer_key': 'same_image',
                      'summary': {'a': c['a'], 'b': c['b'], 'inliers': c['inliers'], 'variant': c['variant'], 'same_paper': c['same_paper'], 'priority': pr}})

    pair_items('matches', 'matches')
    vpath = os.path.join(D, 'clones', 'verdicts.jsonl')
    done = done_keys(vpath)
    for c in load(os.path.join(D, 'clones', 'candidates.json')):
        key = f"{c['panel']}|{c['variant']}|{c['offset'][0]},{c['offset'][1]}"
        if key in done or not os.path.exists(c['composite']):
            continue
        p, y, label, cap = judge.fig_info(metas, c['panel'])
        prompt = judge.CLONE_PROMPT.format(dx=c['offset'][0], dy=c['offset'][1], n=c['n'], var=c['variant'], p=p, y=y, label=label, cap=cap)
        Q.append({'kind': 'clones', 'key': key, 'composite': c['composite'], 'prompt': prompt, 'verdict_file': vpath, 'answer_key': 'duplicated_region',
                  'summary': {'panel': c['panel'], 'n': c['n'], 'variant': c['variant'], 'offset': c['offset']}})
    for sub in ('km', 'blots'):
        vpath = os.path.join(D, sub, 'verdicts.jsonl')
        done = done_keys(vpath)
        for c in load(os.path.join(D, sub, 'candidates.json')):
            if not c.get('prompt') or c['key'] in done or not os.path.exists(c.get('composite', '')):
                continue
            Q.append({'kind': sub, 'key': c['key'], 'composite': c['composite'], 'prompt': c['prompt'], 'verdict_file': vpath, 'answer_key': c.get('answer_key', 'same_image'),
                      'summary': {k: v for k, v in c.items() if k not in ('prompt', 'composite')}})
    pair_items('plots', 'plots')
    if a.max_items:
        Q = Q[:a.max_items]
    for i, q in enumerate(Q, 1):
        q['n'] = i
    od = os.path.join(D, 'review')
    os.makedirs(od, exist_ok=True)
    json.dump(Q, open(os.path.join(od, 'queue.json'), 'w'), indent=0)
    kinds = {}
    for q in Q:
        kinds[q['kind']] = kinds.get(q['kind'], 0) + 1
    print(f'review queue: {len(Q)} items {kinds} -> {od}/queue.json')


if __name__ == '__main__':
    main()
