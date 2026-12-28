"""Write the review report: data/matches/REPORT.md

Sections: corpus counts; pairs the model called "yes" or "partial" (same image under
different labels); copy-move candidates the model called "yes"; text checks (arithmetic,
repeated table runs across papers, chatbot phrases, retractions).
Every item listed still needs a human read of the originals before anything is said publicly.
"""
import argparse, json, os


def load_jsonl(p):
    if not os.path.exists(p):
        return []
    return [json.loads(l) for l in open(p) if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    a = ap.parse_args()
    D = a.data
    index = json.load(open(os.path.join(D, 'panels', 'index.json'))) if os.path.exists(os.path.join(D, 'panels', 'index.json')) else []
    cands = json.load(open(os.path.join(D, 'matches', 'candidates.json'))) if os.path.exists(os.path.join(D, 'matches', 'candidates.json')) else []
    clones = json.load(open(os.path.join(D, 'clones', 'candidates.json'))) if os.path.exists(os.path.join(D, 'clones', 'candidates.json')) else []
    text = json.load(open(os.path.join(D, 'text', 'findings.json'))) if os.path.exists(os.path.join(D, 'text', 'findings.json')) else {}
    metas = {}
    for fn in os.listdir(os.path.join(D, 'meta')):
        m = json.load(open(os.path.join(D, 'meta', fn)))
        metas[m['pmcid']] = m
    ok_papers = [m for m in metas.values() if not m.get('error') and m.get('figs')]
    pv = load_jsonl(os.path.join(D, 'matches', 'verdicts.jsonl'))
    cv = load_jsonl(os.path.join(D, 'clones', 'verdicts.jsonl'))

    def info(pid):
        pmcid, rest = pid.split('/', 1)
        href = rest.rsplit('_p', 1)[0]
        m = metas.get(pmcid, {})
        f = next((x for x in m.get('figs', []) if x['href'] == href), {})
        return m, f

    def link(m):
        return f"https://pmc.ncbi.nlm.nih.gov/articles/{m.get('pmcid')}/" if str(m.get('pmcid', '')).startswith('PMC') else (m.get('pdf_url') or '')

    pc = {'yes': 0, 'partial': 0, 'no': 0, 'error': 0}
    hits = []
    for v in pv:
        s = ((v.get('verdict') or {}).get('same_image') or 'error').lower()
        pc[s if s in pc else 'error'] += 1
        if s in ('yes', 'partial'):
            hits.append(v)
    hits.sort(key=lambda v: (-(v.get('verdict') or {}).get('confidence', 0), -v['inliers']))
    cc = {'yes': 0, 'unclear': 0, 'no': 0, 'error': 0}
    chits = []
    for v in cv:
        s = ((v.get('verdict') or {}).get('duplicated_region') or 'error').lower()
        cc[s if s in cc else 'error'] += 1
        if s == 'yes':
            chits.append(v)
    chits.sort(key=lambda v: -(v.get('verdict') or {}).get('confidence', 0))

    out = ["# Integrity scan, melanoma trial publications\n",
           f"Papers with figures: {len(ok_papers)} (of {len(metas)} records). Panels: {len(index)}. "
           f"Pair candidates after geometric check: {len(cands)}; judged {len(pv)} (same image {pc['yes']}, partial {pc['partial']}, no {pc['no']}, errors {pc['error']}). "
           f"Copy-move candidates: {len(clones)}; judged {len(cv)} (yes {cc['yes']}, unclear {cc['unclear']}, no {cc['no']}). "
           f"Text checks on {text.get('papers_checked', 0)} papers: arithmetic mismatches {len(text.get('arithmetic', []))}, repeated table runs {len(text.get('table_runs', []))}, "
           f"chatbot or hidden-instruction phrases {len(text.get('phrases', []))}, retracted {len(text.get('retracted', []))}.\n",
           "Wording: items below are what an automated matcher and one model read found. Nothing is a finding until a person has compared the originals. "
           "The innocent explanation is given whenever the model saw one.\n",
           "## A. Same image under different labels (pairs)\n"]
    for i, v in enumerate(hits, 1):
        ma, fa = info(v['a'])
        mb, fb = info(v['b'])
        vd = v.get('verdict') or {}
        out.append(f"### A{i}. {vd.get('same_image')} (confidence {vd.get('confidence')}), {v['inliers']} inliers, {v['variant']}, {'same paper' if v['same_paper'] else 'two papers'}, priority {v.get('priority', '?')}\n")
        out.append(f"- Composite: `{v['composite']}`")
        for tag, m, f, pid in (('A', ma, fa, v['a']), ('B', mb, fb, v['b'])):
            out.append(f"- {tag}: {m.get('pmcid')} ({m.get('year')}, {m.get('journal')}), {f.get('label') or pid}. Trials: {', '.join(m.get('ncts', [])[:6])}. {link(m)}")
            out.append(f"  - Caption: {(f.get('caption') or '')[:400]}")
        out.append(f"- What matches: {vd.get('what_matches')}")
        out.append(f"- Labels differ: {vd.get('labels_differ')}. Innocent explanation: {vd.get('innocent_explanation')}")
        out.append(f"- Note: {vd.get('note')}\n")
    out.append("## B. Region repeated inside one panel (copy-move)\n")
    for i, v in enumerate(chits, 1):
        m, f = info(v['panel'])
        vd = v.get('verdict') or {}
        out.append(f"### B{i}. confidence {vd.get('confidence')}, {v['n']} matched points, {v['variant']}, offset {v['offset']}\n")
        out.append(f"- Composite: `{v['composite']}`")
        out.append(f"- {m.get('pmcid')} ({m.get('year')}, {m.get('journal')}), {f.get('label') or v['panel']}. Trials: {', '.join(m.get('ncts', [])[:6])}. {link(m)}")
        out.append(f"  - Caption: {(f.get('caption') or '')[:400]}")
        out.append(f"- What matches: {vd.get('what_matches')}")
        out.append(f"- Innocent explanation: {vd.get('innocent_explanation')}")
        out.append(f"- Note: {vd.get('note')}\n")
    out.append("## C. Text checks\n")
    out.append("### C1. Repeated runs of table values (cross-paper first)\n")
    for t in text.get('table_runs', [])[:60]:
        out.append(f"- {'two papers' if t['cross_paper'] else 'one paper'}: {t['places']} values {', '.join(t['values'][:12])}{' ...' if len(t['values']) > 12 else ''}")
    out.append("\n### C2. Stated percentage does not match k of n\n")
    for t in text.get('arithmetic', [])[:80]:
        out.append(f"- {t['pmcid']}: {t['k']} of {t['n']} stated {t['stated']}% (computed {t['computed']}%). Context: ...{t['context'].strip()}...")
    out.append("\n### C3. Chatbot leftovers or hidden instructions\n")
    for t in text.get('phrases', [])[:40]:
        out.append(f"- {t['pmcid']}: /{t['phrase']}/ ...{t['context'].strip()}...")
    out.append("\n### C4. Retracted (per the PMC record)\n")
    for t in text.get('retracted', []):
        out.append(f"- {t['pmcid']}: {t.get('title')} (trials {', '.join(t.get('ncts') or [])})")

    def lj(*parts):
        q = os.path.join(D, *parts)
        return json.load(open(q)) if os.path.exists(q) else None

    def mlink(pmcid):
        return f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/" if str(pmcid).startswith('PMC') else ''

    # D. statistics
    st = lj('stats', 'findings.json') or {}
    rng = lj('rng', 'hits.json') or []
    out.append("\n## D. Statistics recomputed from the full text\n")
    cnt = st.get('counts', {})
    out.append(f"Papers {st.get('papers_checked', 0)}. statcheck results {cnt.get('stat_results', 0)}, inconsistent {cnt.get('stat_inconsistent', 0)}. "
               f"Carlisle baseline tables scored {cnt.get('carlisle_scored', 0)}, flagged {cnt.get('carlisle_flag', 0)}. Ratio/CI/p triples checked {cnt.get('ratios_checked', 0)}, with issues {len(st.get('hr_ci_p', []))}. "
               f"Seeded-RNG table hits {len(rng)}. Text recycling pairs {len(st.get('recycling', []))}.\n")
    out.append("### D1. Carlisle test: baseline arms too alike or too different (randomised trials)\n")
    for k in sorted([k for k in st.get('carlisle', []) if k.get('flag')], key=lambda k: k['p_similar']):
        out.append(f"- {k['pmcid']}: {k['flag']} (p_similar {k['p_similar']:.2g}, p_diff {k['p_diff']:.2g}, {k['n_cont']} continuous variables, arms n={k['ns']}). {k['table'][:120]}. {mlink(k['pmcid'])}")
    out.append("\n### D2. Ratio, confidence interval and p-value that do not agree (full text)\n")
    for r in sorted(st.get('hr_ci_p', []), key=lambda r: -r['gross'])[:80]:
        out.append(f"- {r['pmcid']}{' GROSS' if r['gross'] else ''}: {r['kind']} {r['estimate']} ({r['ci'][0]} to {r['ci'][1]}), p {r['p_reported']}; {'; '.join(r['issues'])}. ...{r['context'].strip()[:160]}...")
    out.append("\n### D3. statcheck: reported p does not follow from the test statistic\n")
    for r in sorted(st.get('statcheck', []), key=lambda r: (-r['gross'], -r['material']))[:60]:
        out.append(f"- {r['pmcid']}{' GROSS' if r['gross'] else ' material' if r['material'] else ''}: {r['kind']}{tuple(r['df'])} = {r['stat']}, p {r['op']} {r['p_rep']} (recomputed {r['p_calc']:.3g}). ...{r['text'].strip()[:120]}...")
    out.append("\n### D4. Table values that follow a seeded random-number stream\n")
    for h in rng[:40]:
        out.append(f"- {h['file']}: {h['where']} matches {h['gen']} seed {h['seed']} offset {h['offset']} (n={h['n']}, residual/tol {h['res_over_tol']:.2f}); values {h['values'][:8]}")
    out.append("\n### D5. Text shared between two papers of the corpus (outside Methods)\n")
    for r in st.get('recycling', [])[:40]:
        out.append(f"- {r['a']} ({r['ya']}) and {r['b']} ({r['yb']}): {r['shared']} shared shingles, {r['frac']:.0%} of the shorter text, {'DISJOINT authors' if r['disjoint_authors'] else str(r['overlap_authors']) + ' shared authors'}")
    out.append("\n### D6. Paper-mill phrases, chatbot residue, hidden reviewer prompts\n")
    for r in st.get('patterns', [])[:40]:
        bits = []
        if r['tortured']:
            bits.append('tortured: ' + ', '.join(f'{k} x{v}' for k, v in r['tortured'].items()))
        if r['llm_hard']:
            bits.append('chatbot: ' + r['llm_hard'][0][:100])
        if r['prompt']:
            bits.append('hidden prompt: ' + r['prompt'][0][:100])
        if r['residue']:
            bits.append('residue: ' + r['residue'][0][:80])
        out.append(f"- {r['pmcid']}: {' | '.join(bits)}")

    # E. plots and survival curves
    km = lj('km', 'findings.json') or {}
    kmv = load_jsonl(os.path.join(D, 'km', 'verdicts.jsonl'))
    plots = lj('plots', 'candidates.json') or []
    plv = load_jsonl(os.path.join(D, 'plots', 'verdicts.jsonl'))
    out.append("\n## E. Plots and survival curves\n")
    kc = km.get('counts', {})
    out.append(f"PDFs read {kc.get('pdfs', 0)}, survival curves found in the vector drawing {kc.get('curves', 0)}. Same step pattern in two places: {len(km.get('km_dup', []))} pairs "
               f"({sum(1 for d in km.get('km_dup', []) if not d['same_paper'])} across papers; judged {len(kmv)}). Curves with more drops than any number at risk: {len(km.get('drops_over_n', []))}. "
               f"Median stated in text vs read from the curve: {len(km.get('median_text', []))}. Curve-ink pairs (raster plots): {len(plots)}, judged {len(plv)}.\n")
    out.append("### E1. The same survival curve in two figures or two papers (model read)\n")
    for v in sorted([v for v in kmv if ((v.get('verdict') or {}).get('same_curve') or '') in ('yes', 'partial')], key=lambda v: -(v.get('verdict') or {}).get('confidence', 0)):
        vd = v['verdict']
        out.append(f"- {vd.get('same_curve')} (confidence {vd.get('confidence')}): {v.get('a')} vs {v.get('b')}, {'same paper' if v.get('same_paper') else 'two papers'}. Labels differ: {vd.get('labels_differ')}. Innocent: {vd.get('innocent_explanation')}. Note: {vd.get('note')}. Composite `{v['composite']}`")
    out.append("\n### E2. Same step pattern, not yet judged (all pairs, same figure included)\n")
    for d in km.get('km_dup', [])[:60]:
        out.append(f"- {d['a']['pmcid']} p{d['a']['page']} and {d['b']['pmcid']} p{d['b']['page']}: {d['steps']} steps identical; {'same figure' if d['same_page'] else 'same paper' if d['same_paper'] else 'TWO PAPERS'}")
    out.append("\n### E3. Curve medians vs medians stated in the text (same unit)\n")
    for d in km.get('median_text', [])[:60]:
        out.append(f"- {d['pmcid']}: text says {d['text']['what'] or 'median'} {d['text']['value']} {d['text']['unit']} (p{d['text']['page']}); curve medians read {d['curve_medians_same_unit']} (closest {d['closest_curve_median']}, p{d['curve_page']}). ...{d['text']['context'][:120]}...")
    out.append("\n### E4. More drops than any number at risk printed under the plot\n")
    for d in km.get('drops_over_n', [])[:40]:
        out.append(f"- {d['pmcid']} p{d['page']}: {d['steps']} drops, largest number at risk {d['max_at_risk']}")
    out.append("\n### E5. Curve ink repeated in raster plots (model read)\n")
    for v in sorted([v for v in plv if ((v.get('verdict') or {}).get('same_image') or '') in ('yes', 'partial')], key=lambda v: -(v.get('verdict') or {}).get('confidence', 0)):
        vd = v['verdict']
        ma, fa = info(v['a'])
        mb, fb = info(v['b'])
        out.append(f"- {vd.get('same_image')} (confidence {vd.get('confidence')}), {v['inliers']} inliers, {v['variant']}: {ma.get('pmcid')} {fa.get('label') or v['a']} vs {mb.get('pmcid')} {fb.get('label') or v['b']}. Labels differ: {vd.get('labels_differ')}. Innocent: {vd.get('innocent_explanation')}. Note: {vd.get('note')}. `{v['composite']}`")

    # F. gels and blots
    bl = lj('blots', 'candidates.json') or []
    blp = lj('blots', 'panels.json') or []
    blv = load_jsonl(os.path.join(D, 'blots', 'verdicts.jsonl'))
    out.append("\n## F. Gels and western blots\n")
    out.append(f"Gel-like panels {len(blp)}; seam candidates {sum(1 for c in bl if c['kind'] == 'seam')}; duplicated-band candidates {sum(1 for c in bl if c['kind'] == 'band_dup')}; judged {len(blv)}.\n")
    out.append("### F1. Splice lines the model agreed with\n")
    for v in sorted([v for v in blv if ((v.get('verdict') or {}).get('splice_line') or '') == 'yes'], key=lambda v: -(v.get('verdict') or {}).get('confidence', 0)):
        vd = v['verdict']
        m, f = info(v['panel'])
        out.append(f"- {m.get('pmcid')} ({m.get('year')}), {f.get('label') or v['panel']}, column {v['x']}: declared {vd.get('declared')}, confidence {vd.get('confidence')}. Innocent: {vd.get('innocent_explanation')}. Note: {vd.get('note')}. `{v['composite']}` {mlink(m.get('pmcid'))}")
    out.append("\n### F2. Bands the model read as the same image\n")
    for v in sorted([v for v in blv if ((v.get('verdict') or {}).get('same_band') or '') == 'yes'], key=lambda v: -(v.get('verdict') or {}).get('confidence', 0)):
        vd = v['verdict']
        m, f = info(v['panel_a'])
        out.append(f"- {m.get('pmcid')} ({m.get('year')}), {f.get('label') or v['panel_a']}{'' if v.get('same_panel') else ' and ' + v['panel_b']}: NCC {v['ncc']} ({v['variant']}), confidence {vd.get('confidence')}. {vd.get('what_matches')} Innocent: {vd.get('innocent_explanation')}. `{v['composite']}` {mlink(m.get('pmcid'))}")

    # G. all papers, open or paywalled: abstracts and the registry
    ab = lj('abstracts', 'findings.json') or {}
    rg = lj('registry', 'findings.json') or {}
    out.append("\n## G. Every paper, paywalled included: abstract and registry checks\n")
    ac, rc = ab.get('counts', {}), rg.get('counts', {})
    out.append(f"Abstracts {ac.get('abstracts', 0)} of {ac.get('pmids', 0)} PMIDs. Arithmetic mismatches in abstracts {len(ab.get('arithmetic', []))}; ratio/CI/p issues {len(ab.get('hr_ci_p', []))}. "
               f"Trial-paper pairs compared with the registry {rc.get('trial_paper_pairs', 0)}: enrollment flags {len(rg.get('enrollment', []))} of {rc.get('enrollment_compared', 0)}, primary endpoint without a shared term {len(rg.get('primary', []))} of {rc.get('primary_compared', 0)}, abstract HR not among posted primary analyses {len(rg.get('posted_hr', []))} of {rc.get('hr_compared', 0)}.\n")
    out.append("### G1. Abstract: ratio, CI and p disagree\n")
    for r in sorted(ab.get('hr_ci_p', []), key=lambda r: -r['gross'])[:60]:
        out.append(f"- PMID {r['pmid']}{' GROSS' if r['gross'] else ''}: {r['kind']} {r['estimate']} ({r['ci'][0]} to {r['ci'][1]}), p {r['p_reported']}; {'; '.join(r['issues'])}")
    out.append("\n### G2. Abstract: stated percentage does not match k of n\n")
    for r in ab.get('arithmetic', [])[:60]:
        out.append(f"- PMID {r['pmid']}: {r['k']} of {r['n']} stated {r['stated']}% (computed {r['computed']}%)")
    out.append("\n### G3. Patients in the abstract vs registry enrollment\n")
    for r in rg.get('enrollment', [])[:60]:
        out.append(f"- {r['nct']} / PMID {r['pmid']} ({r['journal']} {r['year']}): abstract {r['paper_n']}, registry actual {r['registry_actual']}. {r['issue']}. {r['title'][:100]}")
    out.append("\n### G4. Primary endpoint in the abstract shares no term with the registry's primary outcomes\n")
    for r in rg.get('primary', [])[:80]:
        out.append(f"- {r['nct']} / PMID {r['pmid']} ({r['journal']} {r['year']}): abstract '{r['abstract_primary'][:100]}' vs registry {r['registry_primary'][:2]}")
    out.append("\n### G5. Hazard ratio in the abstract not among the posted primary analyses\n")
    for r in rg.get('posted_hr', [])[:60]:
        out.append(f"- {r['nct']} / PMID {r['pmid']} ({r['journal']} {r['year']}): abstract HR {r['abstract_hr']}, posted {r['posted_primary_hr']}")
    path = os.path.join(D, 'matches', 'REPORT.md')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'w').write('\n'.join(out) + '\n')
    print(f"report: {path} | pair hits {len(hits)}/{len(pv)} | clone hits {len(chits)}/{len(cv)} | text: {len(text.get('table_runs', []))} runs, {len(text.get('arithmetic', []))} arithmetic, {len(text.get('phrases', []))} phrases, {len(text.get('retracted', []))} retracted")


if __name__ == '__main__':
    main()
