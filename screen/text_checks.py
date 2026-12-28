"""Text-level integrity checks on the full-text XML of every PMC paper in the corpus.

Checks (all cheap, no model):
  1. arithmetic: "k of n (p%)" and "k/n (p%)" statements whose percentage does not match k/n
  2. table runs: identical runs of 6+ numeric cells appearing in two different papers,
     or twice in one paper under different tables (same numbers under different labels)
  3. chatbot leftovers and hidden instructions to automated reviewers (phrases)
  4. retraction flag carried by the PMC open-data record (set by license_pass.py)
XML is read from data/xml/{PMCID}.xml, downloaded from the bucket when missing.
Output: data/text/findings.json and a short summary on stdout.
"""
import argparse, collections, glob, json, os, re, time
import requests
from lxml import etree

S3 = 'https://pmc-oa-opendata.s3.amazonaws.com'
PHRASES = [
    r"as an ai language model", r"as a large language model", r"regenerate response", r"i'm sorry, but i cannot",
    r"as of my last knowledge update", r"i cannot browse the internet", r"certainly! here", r"here is a possible",
    r"ignore (all )?previous instructions", r"give a positive review", r"do not highlight any negatives",
    r"for llm reviewers", r"ai reviewers?:", r"recommend accept(ance|ing) this paper",
]
NUM = r'-?\d+(?:[.,]\d+)?'


def text(el):
    return re.sub(r'\s+', ' ', ''.join(el.itertext())).strip()


def arithmetic(body):
    out = []
    for m in re.finditer(r'\b(\d{1,5})\s*(?:of|out of|/)\s*(\d{1,5})\s*(?:patients|participants|subjects|cases|pts)?\s*\(\s*(\d{1,3}(?:\.\d+)?)\s*%\s*\)', body):
        k, n, p = int(m.group(1)), int(m.group(2)), float(m.group(3))
        if n == 0 or k > n:
            continue
        true = 100.0 * k / n
        decimals = len(m.group(3).split('.')[1]) if '.' in m.group(3) else 0
        tol = 0.5 * 10 ** (-decimals) + 0.011
        if abs(true - p) > tol:
            out.append({'k': k, 'n': n, 'stated': p, 'computed': round(true, 2), 'context': body[max(0, m.start() - 80): m.end() + 40]})
    return out


def table_runs(root, pmcid):
    runs = []
    for tw in root.iter('table-wrap'):
        label = text(tw.find('label')) if tw.find('label') is not None else (tw.get('id') or 'table')
        for tr in tw.iter('tr'):
            cells = [text(td) for td in tr if td.tag in ('td', 'th')]
            nums = []
            for c in cells:
                m = re.fullmatch(r'\s*(' + NUM + r')\s*(?:\(.*\))?\s*%?\s*', c)
                if m:
                    nums.append(m.group(1).replace(',', '.'))
                else:
                    if len(nums) >= 6:
                        runs.append((tuple(nums), pmcid, label))
                    nums = []
            if len(nums) >= 6:
                runs.append((tuple(nums), pmcid, label))
    # drop trivial runs (all equal, or simple integer ladders)
    keep = []
    for r, p, l in runs:
        vals = [float(x) for x in r]
        if len(set(vals)) <= 2:
            continue
        if all(v == int(v) for v in vals) and all(abs(vals[i + 1] - vals[i]) in (0, 1) for i in range(len(vals) - 1)):
            continue
        keep.append((r, p, l))
    return keep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    a = ap.parse_args()
    xml_dir = os.path.join(a.data, 'xml')
    os.makedirs(xml_dir, exist_ok=True)
    findings = {'arithmetic': [], 'phrases': [], 'table_runs': [], 'retracted': [], 'papers_checked': 0}
    all_runs = collections.defaultdict(list)
    for mp in sorted(glob.glob(os.path.join(a.data, 'meta', '*.json'))):
        m = json.load(open(mp))
        pmcid = m['pmcid']
        if m.get('error') or not pmcid.startswith('PMC') or not m.get('version'):
            continue
        if m.get('retracted'):
            findings['retracted'].append({'pmcid': pmcid, 'title': m.get('title'), 'ncts': m.get('ncts')})
        xp = os.path.join(xml_dir, f'{pmcid}.xml')
        if not os.path.exists(xp):
            folder = f"{pmcid}.{m['version']}"
            try:
                r = requests.get(f'{S3}/{folder}/{folder}.xml', timeout=90)
                if r.status_code != 200:
                    continue
                open(xp, 'wb').write(r.content)
                time.sleep(0.1)
            except requests.RequestException:
                continue
        try:
            root = etree.fromstring(open(xp, 'rb').read())
        except etree.XMLSyntaxError:
            continue
        findings['papers_checked'] += 1
        body_el = root.find('.//body')
        body = text(body_el) if body_el is not None else text(root)
        for f in arithmetic(body):
            f['pmcid'] = pmcid
            findings['arithmetic'].append(f)
        low = text(root).lower()
        for ph in PHRASES:
            for mm in re.finditer(ph, low):
                findings['phrases'].append({'pmcid': pmcid, 'phrase': ph, 'context': low[max(0, mm.start() - 100): mm.end() + 100]})
        for r, p, l in table_runs(root, pmcid):
            all_runs[r].append((p, l))
    for r, places in all_runs.items():
        papers = {p for p, _ in places}
        tables = {(p, l) for p, l in places}
        if len(papers) >= 2 or len(tables) >= 2:
            findings['table_runs'].append({'values': list(r), 'places': sorted(tables), 'cross_paper': len(papers) >= 2})
    findings['table_runs'].sort(key=lambda x: (not x['cross_paper'], -len(x['values'])))
    os.makedirs(os.path.join(a.data, 'text'), exist_ok=True)
    json.dump(findings, open(os.path.join(a.data, 'text', 'findings.json'), 'w'), indent=0)
    print(f"papers checked {findings['papers_checked']}: arithmetic mismatches {len(findings['arithmetic'])}, phrases {len(findings['phrases'])}, "
          f"repeated table runs {len(findings['table_runs'])} (cross-paper {sum(1 for t in findings['table_runs'] if t['cross_paper'])}), retracted {len(findings['retracted'])}")


if __name__ == '__main__':
    main()
