"""The fetch plan: for every paper of the target list that is not in the inbox yet, the links a browser needs.

Per paper: PMID, DOI (from PubMed), the PubMed page, the publisher page (https://doi.org/<doi>) and, when a
library proxy prefix is given, the same page through the proxy. Status lives in data/fetch/status.json and is
updated by fetch_collect.py as PDFs arrive; this script only (re)builds the plan around it.

  python screen/fetch_plan.py --targets targets/melanoma_wall_list.csv --data data --inbox inbox \
      [--proxy "https://login.ezproxy.myuniversity.edu/login?url="] [--priority 1] [--limit 50]

Proxy forms that work: an EZproxy login prefix ("https://proxy.lib.x.edu/login?url=", the DOI URL is appended)
or a host rewrite ("doi-org.proxy.lib.x.edu": doi.org is replaced by it). Ask the user for the one their library
uses; it is printed on any article page they open through the library.
"""
import argparse, csv, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ingest, pubmed  # noqa: E402


def proxied(url, proxy):
    if not proxy:
        return url
    if proxy.startswith('http'):
        return proxy + url
    return url.replace('doi.org', proxy, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--targets', required=True)
    ap.add_argument('--data', required=True)
    ap.add_argument('--inbox', required=True)
    ap.add_argument('--proxy', default='')
    ap.add_argument('--priority', type=int, default=0, help='only rows whose priority starts with this digit (1 = result papers)')
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    od = os.path.join(a.data, 'fetch')
    os.makedirs(od, exist_ok=True)
    rows = list(csv.DictReader(open(a.targets)))
    if a.priority:
        rows = [r for r in rows if (r.get('priority') or '').startswith(str(a.priority))]
    have = {ingest.pmid_from_name(f) for f in os.listdir(a.inbox) if f.lower().endswith('.pdf')}
    spath = os.path.join(od, 'status.json')
    status = json.load(open(spath)) if os.path.exists(spath) else {}
    cpath = os.path.join(od, 'pubmed.json')
    cache = json.load(open(cpath)) if os.path.exists(cpath) else {}
    todo = [r for r in rows if r['pmid'] not in have and status.get(r['pmid'], {}).get('state') not in ('done', 'no_access', 'not_found')]
    if a.limit:
        todo = todo[:a.limit]
    missing = [r['pmid'] for r in todo if r['pmid'] not in cache]
    if missing:
        print(f'PubMed records for {len(missing)} papers...', flush=True)
        cache.update(pubmed.fetch(missing))
        json.dump(cache, open(cpath, 'w'))
    plan = []
    for r in todo:
        rec = cache.get(r['pmid'], {})
        doi = rec.get('doi')
        pub = f'https://doi.org/{doi}' if doi else ''
        plan.append({'pmid': r['pmid'], 'doi': doi, 'title': (rec.get('title') or '')[:140], 'journal': rec.get('journal') or r.get('journal'), 'year': rec.get('year') or r.get('year'),
                     'priority': r.get('priority'), 'pubmed': f"https://pubmed.ncbi.nlm.nih.gov/{r['pmid']}/", 'publisher': pub, 'via_proxy': proxied(pub, a.proxy) if pub else '',
                     'pmc': f"https://pmc.ncbi.nlm.nih.gov/articles/{rec['pmcid']}/" if rec.get('pmcid') else '', 'state': status.get(r['pmid'], {}).get('state', 'todo')})
    json.dump({'proxy': a.proxy, 'items': plan}, open(os.path.join(od, 'plan.json'), 'w'), indent=1)
    done = sum(1 for r in rows if r['pmid'] in have)
    print(f'plan: {len(plan)} papers to fetch ({sum(1 for p in plan if p["doi"])} with a DOI), {done} already in the inbox, '
          f'{sum(1 for s in status.values() if s.get("state") == "no_access")} marked no access -> {od}/plan.json')


if __name__ == '__main__':
    main()
