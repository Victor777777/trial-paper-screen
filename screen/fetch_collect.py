"""Move the PDFs the browser just downloaded into the inbox under their PMID, and keep the fetch status.

  python screen/fetch_collect.py --data data --inbox inbox [--downloads ~/Downloads] [--since-minutes 30]
      every PDF in the downloads folder newer than --since-minutes is opened, its DOI read from the first pages
      and matched to the plan; a match is moved to inbox/PMID<pmid>.pdf and marked done
  python screen/fetch_collect.py --data data --inbox inbox --expect 12345678 [--downloads ...]
      same, but the newest PDF of the last few minutes is taken as this PMID when no DOI can be read from it
  python screen/fetch_collect.py --data data --inbox inbox --mark 12345678 no_access "publisher shows a paywall"
      record a state without a file: no_access, not_found, login_needed, captcha, failed
  python screen/fetch_collect.py --data data --inbox inbox --next [--n 1]
      print the next item(s) to fetch (state todo), as JSON
"""
import argparse, datetime, json, os, shutil, sys, time

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ingest  # noqa: E402


def read_doi(path):
    try:
        doc = pymupdf.open(path)
        d = ingest.doi_in_pdf(doc)
        n = len(doc)
        doc.close()
        return (d or '').lower(), n
    except Exception:
        return '', 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--inbox', required=True)
    ap.add_argument('--downloads', default=os.path.expanduser('~/Downloads'))
    ap.add_argument('--since-minutes', type=float, default=30)
    ap.add_argument('--expect', default='')
    ap.add_argument('--mark', nargs=2, metavar=('PMID', 'STATE'), default=None)
    ap.add_argument('--note', default='')
    ap.add_argument('--next', action='store_true')
    ap.add_argument('--n', type=int, default=1)
    a = ap.parse_args()
    od = os.path.join(a.data, 'fetch')
    spath = os.path.join(od, 'status.json')
    status = json.load(open(spath)) if os.path.exists(spath) else {}
    plan = json.load(open(os.path.join(od, 'plan.json')))['items']
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')

    def save():
        json.dump(status, open(spath, 'w'), indent=1)

    if a.mark:
        pmid, state = a.mark
        status[pmid] = {'state': state, 'note': a.note, 'at': now}
        save()
        print(f'{pmid}: {state} {a.note}')
        return
    if a.next:
        out = [p for p in plan if status.get(p['pmid'], {}).get('state', p.get('state', 'todo')) == 'todo'][:a.n]
        print(json.dumps(out, indent=1))
        return
    by_doi = {p['doi'].lower(): p for p in plan if p.get('doi')}
    cutoff = time.time() - a.since_minutes * 60
    files = [os.path.join(a.downloads, f) for f in os.listdir(a.downloads) if f.lower().endswith('.pdf')]
    files = sorted((f for f in files if os.path.getmtime(f) >= cutoff), key=os.path.getmtime, reverse=True)
    moved = []
    for f in files:
        doi, pages = read_doi(f)
        p = by_doi.get(doi)
        if not p and a.expect and f == files[0]:
            p = next((x for x in plan if x['pmid'] == a.expect), None)
        if not p or pages == 0:
            continue
        dst = os.path.join(a.inbox, f"PMID{p['pmid']}.pdf")
        if os.path.exists(dst):
            os.remove(f)
            continue
        shutil.move(f, dst)
        status[p['pmid']] = {'state': 'done', 'pages': pages, 'file': os.path.basename(dst), 'at': now}
        moved.append((p['pmid'], pages, p.get('journal')))
    save()
    for pmid, pages, j in moved:
        print(f'inbox/PMID{pmid}.pdf ({pages} pages, {j})')
    left = sum(1 for p in plan if status.get(p['pmid'], {}).get('state', 'todo') == 'todo')
    print(f'collected {len(moved)}; done {sum(1 for s in status.values() if s.get("state") == "done")}, left to fetch {left}')
    if a.expect and not any(m[0] == a.expect for m in moved):
        print(f'no new PDF matched PMID {a.expect} (nothing recent in {a.downloads}, or its DOI differs from the plan)')


if __name__ == '__main__':
    main()
