"""Put together what leaves the machine: out/findings.json and out/REPORT.md.

Both contain PMIDs, trial numbers, numbers read from the papers, short quoted contexts and the verdicts.
Neither contains a PDF, a figure, a composite image or a file path into your folders: those stay in data/.
"""
import argparse, datetime, json, os, shutil

STRIP = {'composite', 'file', 'inbox_file', 'pdf_source'}


def clean(x):
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items() if k not in STRIP}
    if isinstance(x, list):
        return [clean(v) for v in x]
    return x


def lj(path):
    if not os.path.exists(path):
        return None
    if path.endswith('.jsonl'):
        return [json.loads(l) for l in open(path) if l.strip()]
    return json.load(open(path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--out', default='out')
    ap.add_argument('--target', default='', help='name of the target list used, for the manifest')
    a = ap.parse_args()
    D = a.data
    os.makedirs(a.out, exist_ok=True)
    papers = []
    for fn in sorted(os.listdir(os.path.join(D, 'meta'))):
        m = json.load(open(os.path.join(D, 'meta', fn)))
        papers.append({'pmid': m.get('pmid'), 'journal': m.get('journal'), 'year': m.get('year'), 'doi': m.get('doi'), 'ncts': m.get('ncts', []), 'images': len(m.get('figs', [])), 'error': m.get('error')})
    out = {'tool': 'trial-paper-screen', 'generated': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'), 'target_list': a.target,
           'papers': papers,
           'verdicts': {k: clean(lj(os.path.join(D, k, 'verdicts.jsonl')) or []) for k in ('matches', 'clones', 'km', 'plots', 'blots')},
           'candidates_counts': {k: len(lj(os.path.join(D, k, 'candidates.json')) or []) for k in ('matches', 'clones', 'km', 'plots', 'blots')},
           'stats': clean(lj(os.path.join(D, 'stats', 'findings.json')) or {}),
           'text': clean(lj(os.path.join(D, 'text', 'findings.json')) or {}),
           'km': clean(lj(os.path.join(D, 'km', 'findings.json')) or {}),
           'abstracts': clean(lj(os.path.join(D, 'abstracts', 'findings.json')) or {}),
           'registry': clean(lj(os.path.join(D, 'registry', 'findings.json')) or {})}
    json.dump(out, open(os.path.join(a.out, 'findings.json'), 'w'), indent=1, default=float)
    rep = os.path.join(D, 'matches', 'REPORT.md')
    if os.path.exists(rep):
        shutil.copyfile(rep, os.path.join(a.out, 'REPORT.md'))
    hits = sum(1 for k in ('matches', 'plots') for v in out['verdicts'][k] if (v.get('verdict') or {}).get('same_image') in ('yes', 'partial'))
    print(f"bundle: {a.out}/findings.json ({len(papers)} papers, {hits} image pairs read as the same image) and {a.out}/REPORT.md. No PDF, no image, no local path inside.")


if __name__ == '__main__':
    main()
