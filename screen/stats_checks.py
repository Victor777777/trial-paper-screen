"""Deterministic statistics and text checks over the JATS XML of the corpus (no model calls).

Per paper (data/xml/{PMCID}.xml, downloaded from the PMC bucket when missing):
  statcheck   recompute p from t/F/chi2/r/z and df (Handmer's port of Nuijten et al.)
  carlisle    baseline-table balance test for randomised arms (Carlisle / Stouffer, Handmer's implementation)
  hr_ci_p     hazard, odds and risk ratios: the point estimate must sit inside its 95% CI, the CI must be
              symmetric on the log scale, and the p-value implied by the CI must agree with the reported p
  patterns    tortured phrases (paper mills), chatbot residue, template residue, hidden prompts to AI reviewers
  recycling   8-word shingles shared between two papers of the corpus outside Methods (self-recycling vs disjoint authors)
Output: data/stats/findings.json
"""
import argparse, collections, json, math, os, re, sys, zlib
import requests
from lxml import etree
from scipy import stats

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ext', 'handmer'))
import carlisle, statcheck, text_patterns as TP  # noqa: E402

S3 = 'https://pmc-oa-opendata.s3.amazonaws.com'
UA = {'User-Agent': 'registry-figure-scan/0.1 (research)'}

RATIO = re.compile(
    r'\b(HR|hazard ratio|aHR|adjusted hazard ratio|OR|odds ratio|RR|risk ratio|relative risk)\b[^.;]{0,30}?'
    r'(?<![\d.])(\d\.\d+)\s*[;,(\[]?\s*(?:(9\d)\s*%\s*(?:CI|confidence interval)|CI)?[,:\s]*(\d\.\d+)\s*(?:to|-|–|−|,)\s*(\d\.\d+)\s*[;)\]]?\s*[;,]?\s*'
    r'(?:P|p)\s*(?:value\s*)?([<=>≤≥])\s*(0?\.\d+|\d\.\d+\s*[x×]\s*10\s*[-−]\s*\d+|\d\.\d+e-\d+)', re.I)


def body_text(root):
    body = root.find('.//body')
    if body is None:
        return '', ''
    full = ' '.join(''.join(body.itertext()).split())
    keep = []
    for sec in body.iterfind('./sec'):
        t = (sec.get('sec-type') or '') + ' ' + (' '.join(''.join(sec.find('title').itertext()).split()) if sec.find('title') is not None else '')
        if re.search(r'method|material|procedure|experimental|statistic|supplement', t, re.I):
            continue
        keep.append(' '.join(''.join(sec.itertext()).split()))
    return (' '.join(keep) if keep else full), full


def pval(s):
    s = s.replace(' ', '').replace('−', '-').replace('×', 'x')
    m = re.match(r'(\d(?:\.\d+)?)x10-?(\d+)', s)
    return float(m.group(1)) * 10 ** -int(m.group(2)) if m else float(s)


def hr_ci_p(text):
    out = []
    text = text.replace('−', '-').replace('–', '-')
    for m in RATIO.finditer(text):
        kind, est, level, lo, hi, op, p = m.groups()
        if level and level != '95':
            continue
        e, l, u = float(est), float(lo), float(hi)
        if not (0 < l < u) or e <= 0:
            continue
        d = min(len(x.split('.')[1]) for x in (est, lo, hi))
        h = 0.5 * 10 ** -d
        pr = pval(p)
        op = op.replace('≤', '<').replace('≥', '>')
        issues = []
        if not (l - h <= e <= u + h):
            issues.append('estimate outside its CI')
        # log-symmetry: centre of the log CI vs log estimate, with rounding slack on all three
        centre = (math.log(l) + math.log(u)) / 2
        slack = (h / l + h / u) / 2 + h / e
        if abs(math.log(e) - centre) > slack + 0.02:
            issues.append('CI not symmetric about the estimate on the log scale')
        # p implied by the CI, over the rounding interval of the three numbers
        ps = []
        for ee in (e - h, e, e + h):
            for ll in (l - h, l + h):
                for uu in (u - h, u + h):
                    if ll <= 0 or uu <= ll or ee <= 0:
                        continue
                    se = (math.log(uu) - math.log(ll)) / (2 * 1.959964)
                    if se <= 0:
                        continue
                    ps.append(2 * stats.norm.sf(abs(math.log(ee)) / se))
        if not ps:
            continue
        pmin, pmax = min(ps), max(ps)
        pc = 2 * stats.norm.sf(abs(math.log(e)) / ((math.log(u) - math.log(l)) / (2 * 1.959964)))
        praw = p.replace(' ', '')
        ph = 0.5 * 10 ** -(len(praw.split('.')[1]) if '.' in praw and 'x' not in praw.lower() and 'e' not in praw.lower() else 2)
        one_sided = re.search(r'one[- ]sided|one[- ]tailed', text[max(0, m.start() - 200): m.end() + 120], re.I) is not None
        if one_sided:
            pmin, pmax = pmin / 2, pmax / 2
            pc = pc / 2
            if op == '=' and pr > 0.5:        # a one-sided p in the wrong direction is reported as 1 - p/2
                pmin, pmax, pc = 1 - pmax, 1 - pmin, 1 - pc
        if op == '=':
            ok = pmin - ph <= pr <= pmax + ph
        elif op == '<':
            ok = pmin < pr
        else:
            ok = pmax > pr
        # a factor-of-3 gap or a change of side at 0.05 is worth a read; smaller gaps are log-rank vs Cox differences
        big = (op == '=' and pr > 0 and abs(math.log10(max(pr, 1e-300)) - math.log10(max(pc, 1e-300))) > math.log10(3)) or \
              (op == '<' and pmin > 3 * pr) or (op == '>' and pmax < pr / 3)
        rep_sig = (pr <= 0.05 if op == '<' else pr < 0.05 if op == '=' else False)
        gross = (pc < 0.05) != rep_sig and op != '>'
        if not ok and (big or gross):
            # a p that fits as a one-sided test when the paper does not say so is listed, but not as gross
            half_ok = (op == '=' and (pmin / 2 - ph <= pr <= pmax / 2 + ph or 1 - pmax / 2 - ph <= pr <= 1 - pmin / 2 + ph)) or (op == '<' and pmin / 2 < pr)
            if half_ok and not one_sided:
                gross = False
                issues.append(f'reported p {op} {pr:g} fits only as a one-sided test (two-sided p from the CI {pc:.3g})')
            else:
                issues.append(f'p implied by the CI is {pc:.3g} (range {pmin:.3g} to {pmax:.3g}), reported p {op} {pr:g}')
        if issues:
            out.append({'kind': kind.upper() if len(kind) <= 3 else kind, 'estimate': e, 'ci': [l, u], 'p_reported': f'{op} {pr:g}', 'p_from_ci': round(pc, 5),
                        'gross': bool(gross and not ok), 'issues': issues, 'context': text[max(0, m.start() - 80): m.end() + 40]})
    return out


def shingles(t, k=8, mod=8):
    w = re.findall(r'[a-z0-9]+', t.lower())
    h = [zlib.crc32(x.encode()) for x in w]
    s = set()
    for i in range(len(h) - k + 1):
        v = 0
        for x in h[i:i + k]:
            v = (v * 1000003 + x) & 0xFFFFFFFFFFFFFFFF
        if v % mod == 0:
            s.add(v)
    return s


def ensure_xml(data, metas, sleep=0.1):
    import time
    xd = os.path.join(data, 'xml')
    os.makedirs(xd, exist_ok=True)
    got = 0
    for m in metas.values():
        pmcid = m['pmcid']
        if not pmcid.startswith('PMC'):
            continue
        p = os.path.join(xd, pmcid + '.xml')
        if os.path.exists(p):
            continue
        v = m.get('version') or '1'
        try:
            r = requests.get(f'{S3}/{pmcid}.{v}/{pmcid}.{v}.xml', headers=UA, timeout=60)
            if r.status_code == 200 and r.content.lstrip()[:1] == b'<':
                open(p, 'wb').write(r.content)
                got += 1
        except requests.RequestException:
            pass
        time.sleep(sleep)
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    D = a.data
    metas = {}
    for fn in os.listdir(os.path.join(D, 'meta')):
        m = json.load(open(os.path.join(D, 'meta', fn)))
        metas[m['pmcid']] = m
    print('xml fetched now:', ensure_xml(D, metas), flush=True)
    files = sorted(f for f in os.listdir(os.path.join(D, 'xml')) if f.endswith('.xml'))
    if a.limit:
        files = files[:a.limit]
    F = {'statcheck': [], 'carlisle': [], 'hr_ci_p': [], 'patterns': [], 'recycling': [], 'papers_checked': 0, 'counts': {}}
    texts = {}
    c = collections.Counter()
    for i, fn in enumerate(files):
        path = os.path.join(D, 'xml', fn)
        pmcid = fn[:-4]
        try:
            root = etree.parse(path, etree.XMLParser(recover=True, huge_tree=True)).getroot()
        except Exception:
            continue
        if root is None:
            continue
        F['papers_checked'] += 1
        s = statcheck.check_xml(path)
        if s and s['n']:
            c['stat_results'] += s['n']
            bad = [r for r in s['results'] if not r['consistent']]
            c['stat_inconsistent'] += len(bad)
            for r in bad:
                F['statcheck'].append({'pmcid': pmcid, **{k: r[k] for k in ('kind', 'df', 'stat', 'op', 'p_rep', 'p_calc', 'gross', 'material', 'anti', 'text')}})
        try:
            k = carlisle.score_one(__import__('pathlib').Path(path))
        except Exception:
            k = None
        if k:
            k['pmcid'] = pmcid
            k['flag'] = 'arms too alike' if k['p_similar'] < 0.01 else 'arms too different' if k['p_diff'] < 0.001 else ''
            k.pop('rows', None)
            F['carlisle'].append(k)
            c['carlisle_scored'] += 1
            c['carlisle_flag'] += bool(k['flag'])
        nm, full = body_text(root)
        for r in hr_ci_p(full):
            r['pmcid'] = pmcid
            F['hr_ci_p'].append(r)
        c['ratios_checked'] += len(RATIO.findall(full.replace('−', '-').replace('–', '-')))
        low = full.lower()
        tort = {p: low.count(p) for p in TP.TORTURED if p in low}
        hard = [full[max(0, m.start() - 80): m.end() + 40] for m in TP.LLM_HARD.finditer(full)][:3]
        prom = [full[max(0, m.start() - 100): m.end() + 100] for m in TP.PROMPT.finditer(full)][:3]
        resid = [full[max(0, m.start() - 60): m.end() + 30] for m in TP.RESIDUE.finditer(full)][:3]
        if tort or hard or prom or resid:
            F['patterns'].append({'pmcid': pmcid, 'tortured': tort, 'llm_hard': hard, 'prompt': prom, 'residue': resid})
        if len(nm) > 2000:
            texts[pmcid] = shingles(nm)
        if i % 200 == 0:
            print(f'  {i}/{len(files)}', flush=True)
    # text recycling between papers of the corpus
    df = collections.Counter(h for s in texts.values() for h in s)
    inv = collections.defaultdict(list)
    for pc, s in texts.items():
        for h in s:
            if df[h] <= 12:
                inv[h].append(pc)
    pair = collections.Counter()
    for h, L in inv.items():
        for x in range(len(L)):
            for y in range(x + 1, len(L)):
                pair[(L[x], L[y])] += 1
    for (x, y), n in pair.most_common():
        if n < 25:
            break
        A = set(metas.get(x, {}).get('authors') or [])
        B = set(metas.get(y, {}).get('authors') or [])
        frac = n / max(1, min(len(texts[x]), len(texts[y])))
        F['recycling'].append({'a': x, 'b': y, 'shared': n, 'frac': round(frac, 3), 'overlap_authors': len(A & B),
                               'disjoint_authors': bool(A and B and not (A & B)), 'ya': metas.get(x, {}).get('year'), 'yb': metas.get(y, {}).get('year')})
    F['counts'] = dict(c)
    od = os.path.join(D, 'stats')
    os.makedirs(od, exist_ok=True)
    json.dump(F, open(os.path.join(od, 'findings.json'), 'w'), indent=0, default=float)
    print(f"papers {F['papers_checked']}; statcheck results {c['stat_results']} inconsistent {c['stat_inconsistent']} (gross {sum(r['gross'] for r in F['statcheck'])}); "
          f"carlisle scored {c['carlisle_scored']} flagged {c['carlisle_flag']}; ratios checked {c['ratios_checked']} with issues {len(F['hr_ci_p'])} (gross {sum(r['gross'] for r in F['hr_ci_p'])}); "
          f"pattern papers {len(F['patterns'])}; recycling pairs {len(F['recycling'])} (disjoint authors {sum(r['disjoint_authors'] for r in F['recycling'])})")


if __name__ == '__main__':
    main()
