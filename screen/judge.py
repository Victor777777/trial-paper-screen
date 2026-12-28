"""Read candidates with a vision model and record a verdict.

Two modes:
  --mode pairs   : data/matches/candidates.json (two panels that share an image region)
  --mode clones  : data/clones/candidates.json  (one panel with a region repeated inside it)
Each composite image plus context goes to the model through the Hermes CLI on this machine
(ChatGPT subscription, no per-token bill):
  hermes chat -q <prompt> --image <composite> --oneshot --provider openai-codex -t context_engine -Q
Verdicts are appended to <mode dir>/verdicts.jsonl (resumable: items already judged are skipped).

Wording rule for everything downstream: "the same image under different labels",
never "fraud" or "manipulation". The model is asked for the innocent explanation first.
"""
import argparse, json, os, re, subprocess, time

PAIR_PROMPT = """You are checking two panels from published scientific figures for image reuse.
The image shows panel A (left) and panel B (right), cut from two figures. Context:

A: paper {pa} ({ya}), {la}. Caption excerpt: {ca}
B: paper {pb} ({yb}), {lb}. Caption excerpt: {cb}
Automated matcher: {inl} geometric inliers, transform {var}, scale {scale}, rotation {rot} degrees. Same paper: {same}.

Answer in JSON only, no prose, with these keys:
"same_image": "yes" | "partial" | "no"   (yes = the same underlying photograph or plot, possibly cropped, rescaled, rotated, mirrored or recoloured; partial = one region shared; no = merely similar)
"confidence": 0 to 1
"what_matches": one sentence naming the identical details you see (shapes, specks, cell outlines, bands, data points)
"labels_differ": "yes" | "no" | "unclear"   (do the captions describe different samples, conditions, time points or groups?)
"innocent_explanation": one sentence: the most likely innocent reason (same control reused and declared, zoom of the same field, same dataset plotted twice, schematic or logo, stock image, shared axis template) or "none apparent"
"note": one short sentence for a human reviewer
Be strict: graphs with identical axes but different data points are "no"; schematics, logos, flow charts and text blocks are "no"."""

CLONE_PROMPT = """You are checking one panel from a published scientific figure for a region that appears twice inside the same image.
The red box and the blue box mark two regions that an automated matcher found to contain the same local features (displacement {dx}, {dy} px, {n} matched points, variant {var}).

Paper {p} ({y}), {label}. Caption excerpt: {cap}

Answer in JSON only, no prose, with these keys:
"duplicated_region": "yes" | "unclear" | "no"   (yes = the boxed regions show the same content copied, for example the same cells, bands, texture or specks repeated; no = the similarity is a regular pattern, symmetric structure, repeated label, scale bar, grid, or merely similar texture)
"confidence": 0 to 1
"what_matches": one sentence naming the identical details, if any
"innocent_explanation": one sentence: the most likely innocent reason (tiled background, repeated text or symbols, symmetric anatomy, regular array such as a microarray or well plate, image compression blocks) or "none apparent"
"note": one short sentence for a human reviewer"""


def run_hermes(prompt, image, timeout=240):
    cmd = ['hermes', 'chat', '-q', prompt, '--image', image, '--oneshot', '--provider', 'openai-codex', '-t', 'context_engine', '-Q']
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, 'timeout'
    out = r.stdout.strip()
    m = re.search(r'\{.*\}', out, flags=re.S)
    if not m:
        return None, (out or r.stderr)[-300:]
    try:
        return json.loads(m.group(0)), None
    except json.JSONDecodeError:
        return None, out[-300:]


def load_metas(data):
    metas = {}
    for fn in os.listdir(os.path.join(data, 'meta')):
        m = json.load(open(os.path.join(data, 'meta', fn)))
        metas[m['pmcid']] = m
    return metas


def fig_info(metas, pid):
    pmcid, rest = pid.split('/', 1)
    href = rest.rsplit('_p', 1)[0]
    m = metas.get(pmcid, {})
    f = next((x for x in m.get('figs', []) if x['href'] == href), {})
    return pmcid, m.get('year'), f.get('label') or href, (f.get('caption') or '')[:700]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--mode', choices=['pairs', 'clones', 'generic'], default='pairs')
    ap.add_argument('--dir', default='', help='generic mode: directory holding candidates.json whose items carry "key", "composite", "prompt" and "answer_key"')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--min-inliers', type=int, default=0)
    ap.add_argument('--max-priority', type=int, default=2, help='pairs: 1 = both panels photo-like, 2 = one of them, 3 = everything')
    ap.add_argument('--p3-min-inliers', type=int, default=80, help='pairs: priority-3 pairs (both plot-like) are still judged when inliers reach this')
    ap.add_argument('--sleep', type=float, default=1.0)
    a = ap.parse_args()
    mdir = a.dir if a.mode == 'generic' else os.path.join(a.data, 'matches' if a.mode == 'pairs' else 'clones')
    if a.mode == 'pairs' and a.dir:
        mdir = a.dir
    cands = json.load(open(os.path.join(mdir, 'candidates.json')))
    metas = load_metas(a.data)
    vpath = os.path.join(mdir, 'verdicts.jsonl')
    done = set()
    if os.path.exists(vpath):
        for line in open(vpath):
            try:
                done.add(json.loads(line)['key'])
            except Exception:
                pass
    n = 0
    for c in cands:
        if a.mode == 'pairs':
            if a.min_inliers and c['inliers'] < a.min_inliers:
                continue
            pr = c.get('priority', 1)
            if pr > a.max_priority and not (pr == 3 and c['inliers'] >= a.p3_min_inliers):
                continue
            key = f"{c['a']}|{c['b']}"
            if key in done:
                continue
            pa, ya, la, ca = fig_info(metas, c['a'])
            pb, yb, lb, cb = fig_info(metas, c['b'])
            prompt = PAIR_PROMPT.format(pa=pa, ya=ya, la=la, ca=ca, pb=pb, yb=yb, lb=lb, cb=cb, inl=c['inliers'], var=c['variant'], scale=c['scale'], rot=c['rot'], same='yes' if c['same_paper'] else 'no')
            summary = {'a': c['a'], 'b': c['b'], 'inliers': c['inliers'], 'variant': c['variant'], 'same_paper': c['same_paper'], 'priority': pr}
        elif a.mode == 'generic':
            key = c['key']
            if key in done or not c.get('prompt'):
                continue
            prompt = c['prompt']
            summary = {k: v for k, v in c.items() if k not in ('prompt', 'composite')}
        else:
            key = f"{c['panel']}|{c['variant']}|{c['offset'][0]},{c['offset'][1]}"
            if key in done:
                continue
            p, y, label, cap = fig_info(metas, c['panel'])
            prompt = CLONE_PROMPT.format(dx=c['offset'][0], dy=c['offset'][1], n=c['n'], var=c['variant'], p=p, y=y, label=label, cap=cap)
            summary = {'panel': c['panel'], 'n': c['n'], 'variant': c['variant'], 'offset': c['offset']}
        t0 = time.time()
        verdict, err = run_hermes(prompt, c['composite'])
        row = {'key': key, **summary, 'composite': c['composite'], 'verdict': verdict, 'error': err, 'seconds': round(time.time() - t0, 1)}
        with open(vpath, 'a') as fh:
            fh.write(json.dumps(row) + '\n')
        n += 1
        v = (verdict or {}).get(c.get('answer_key', 'same_image') if a.mode == 'generic' else 'same_image' if a.mode == 'pairs' else 'duplicated_region', 'ERR')
        print(f'[{n}] {key} -> {v} ({row["seconds"]}s) {err or ""}', flush=True)
        if a.limit and n >= a.limit:
            break
        time.sleep(a.sleep)
    print(f'judged {n} new {a.mode}; verdicts in {vpath}')


if __name__ == '__main__':
    main()
