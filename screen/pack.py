"""Pack the fetched PDFs for a private hand-over to the researcher who asked for them.

  python screen/pack.py --inbox inbox --data data [--out out] [--name melanoma]

Writes out/<name>-papers-<date>.zip with the PDFs named by PMID and a manifest.json (PMID, DOI, journal, year,
pages, state) so the receiver can check the batch against their list. The zip is for one person who asked for
these papers; it is not for posting anywhere.
"""
import argparse, datetime, json, os, zipfile

import pymupdf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--inbox', required=True)
    ap.add_argument('--data', required=True)
    ap.add_argument('--out', default='out')
    ap.add_argument('--name', default='papers')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    ppath = os.path.join(a.data, 'fetch', 'plan.json')
    cache_path = os.path.join(a.data, 'fetch', 'pubmed.json')
    plan = {p['pmid']: p for p in (json.load(open(ppath))['items'] if os.path.exists(ppath) else [])}
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    spath = os.path.join(a.data, 'fetch', 'status.json')
    status = json.load(open(spath)) if os.path.exists(spath) else {}
    date = datetime.date.today().isoformat()
    zpath = os.path.join(a.out, f'{a.name}-papers-{date}.zip')
    manifest = {'generated': date, 'papers': [], 'no_access': [k for k, v in status.items() if v.get('state') == 'no_access'],
                'failed': [k for k, v in status.items() if v.get('state') in ('failed', 'captcha', 'not_found')]}
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(a.inbox)):
            if not f.lower().endswith('.pdf'):
                continue
            pmid = ''.join(ch for ch in f if ch.isdigit())
            try:
                doc = pymupdf.open(os.path.join(a.inbox, f))
                pages = len(doc)
                doc.close()
            except Exception:
                pages = 0
            rec = cache.get(pmid) or plan.get(pmid) or {}
            manifest['papers'].append({'pmid': pmid, 'file': f, 'pages': pages, 'doi': rec.get('doi'), 'journal': rec.get('journal'), 'year': rec.get('year'), 'title': (rec.get('title') or '')[:140]})
            z.write(os.path.join(a.inbox, f), f)
        z.writestr('manifest.json', json.dumps(manifest, indent=1))
    mb = os.path.getsize(zpath) / 1e6
    print(f"{zpath}: {len(manifest['papers'])} PDFs, {mb:.0f} MB; no access {len(manifest['no_access'])}, failed {len(manifest['failed'])}. Hand it to the person who asked, privately.")


if __name__ == '__main__':
    main()
