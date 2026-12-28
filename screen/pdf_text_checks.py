"""Statistics and text checks on the text of each PDF (no model calls).

The published checks were written for PMC's XML; here the text comes out of the PDF itself, so there is no
table structure (no Carlisle baseline test, no repeated-table-run check) and Methods cannot be separated
from Results. Everything else runs unchanged:
  statcheck    recompute p from t, F, chi2, r, z and df (Handmer's port of Nuijten et al.)
  hr_ci_p      hazard, odds and risk ratios: estimate inside its 95% CI, CI symmetric on the log scale,
               p implied by the CI vs the p printed
  arithmetic   "k of n (p%)" statements whose percentage does not match k / n
  patterns     tortured phrases, chatbot residue, template residue, hidden prompts to AI reviewers
  recycling    8-word shingles shared between two papers of this batch
Output: data/stats/findings.json and data/text/findings.json (same shapes as the XML versions, so the report reads them).
"""
import argparse, collections, json, os, re, sys

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ext', 'handmer'))
import stats_checks, text_checks  # noqa: E402
import statcheck, text_patterns as TP  # noqa: E402


def pdf_text(path):
    doc = pymupdf.open(path)
    t = ' '.join(' '.join(page.get_text().split()) for page in doc)
    doc.close()
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    a = ap.parse_args()
    D = a.data
    metas = {}
    for fn in os.listdir(os.path.join(D, 'meta')):
        m = json.load(open(os.path.join(D, 'meta', fn)))
        metas[m['pmcid']] = m
    F = {'statcheck': [], 'carlisle': [], 'hr_ci_p': [], 'patterns': [], 'recycling': [], 'papers_checked': 0, 'counts': {}}
    T = {'arithmetic': [], 'phrases': [], 'table_runs': [], 'retracted': [], 'papers_checked': 0}
    texts = {}
    c = collections.Counter()
    for pid, m in sorted(metas.items()):
        path = os.path.join(D, 'pdf', pid + '.pdf')
        if not os.path.exists(path):
            continue
        try:
            full = pdf_text(path)
        except Exception:
            continue
        if len(full) < 500:
            continue
        F['papers_checked'] += 1
        T['papers_checked'] += 1
        one = bool(re.search(r'one-?tailed|one-?sided|directional hypothes', full, re.I))
        res = statcheck.check_text(full, one)
        corrected = bool(re.search(r'bonferroni|holm|fdr|false discovery|benjamini|tukey|sidak|corrected|permutation|adjusted p', full, re.I))
        for r in res:
            if corrected and not r['anti'] and not r['gross']:
                r['material'] = False
        c['stat_results'] += len(res)
        bad = [r for r in res if not r['consistent']]
        c['stat_inconsistent'] += len(bad)
        for r in bad:
            F['statcheck'].append({'pmcid': pid, **{k: r[k] for k in ('kind', 'df', 'stat', 'op', 'p_rep', 'p_calc', 'gross', 'material', 'anti', 'text')}})
        for r in stats_checks.hr_ci_p(full):
            r['pmcid'] = pid
            F['hr_ci_p'].append(r)
        c['ratios_checked'] += len(stats_checks.RATIO.findall(full.replace('−', '-').replace('–', '-')))
        for r in text_checks.arithmetic(full):
            r['pmcid'] = pid
            T['arithmetic'].append(r)
        low = full.lower()
        for ph in text_checks.PHRASES:
            for mm in re.finditer(ph, low):
                T['phrases'].append({'pmcid': pid, 'phrase': ph, 'context': low[max(0, mm.start() - 100): mm.end() + 100]})
        tort = {p: low.count(p) for p in TP.TORTURED if p in low}
        hard = [full[max(0, mm.start() - 80): mm.end() + 40] for mm in TP.LLM_HARD.finditer(full)][:3]
        prom = [full[max(0, mm.start() - 100): mm.end() + 100] for mm in TP.PROMPT.finditer(full)][:3]
        resid = [full[max(0, mm.start() - 60): mm.end() + 30] for mm in TP.RESIDUE.finditer(full)][:3]
        if tort or hard or prom or resid:
            F['patterns'].append({'pmcid': pid, 'tortured': tort, 'llm_hard': hard, 'prompt': prom, 'residue': resid})
        if len(full) > 2000:
            texts[pid] = stats_checks.shingles(full)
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
    for d, obj in (('stats', F), ('text', T)):
        os.makedirs(os.path.join(D, d), exist_ok=True)
        json.dump(obj, open(os.path.join(D, d, 'findings.json'), 'w'), indent=0, default=float)
    print(f"papers {F['papers_checked']}; statcheck results {c['stat_results']} inconsistent {c['stat_inconsistent']} (gross {sum(r['gross'] for r in F['statcheck'])}); "
          f"ratios checked {c['ratios_checked']} with issues {len(F['hr_ci_p'])} (gross {sum(r['gross'] for r in F['hr_ci_p'])}); arithmetic mismatches {len(T['arithmetic'])}; "
          f"pattern papers {len(F['patterns'])}; recycling pairs {len(F['recycling'])}")


if __name__ == '__main__':
    main()
