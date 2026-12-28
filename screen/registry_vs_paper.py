"""Registry record vs publication, for every trial with a RESULT or DERIVED reference (paywalled papers
included, through their PubMed abstract). Needs <condition>/registry_slice.json and data/abstracts/abstracts.json.
  enrollment     the number of patients the abstract says were randomised or enrolled vs the registry's actual
                 enrollment (more randomised than enrolled is impossible; far fewer is worth a read)
  primary        the abstract's stated primary endpoint vs the registry's primary outcome measures (no shared
                 key term = candidate outcome switch; the registry's version history is not checked here)
  posted_hr      a hazard ratio in the abstract that is not among the posted primary-outcome analyses
Output: data/registry/findings.json"""
import argparse, json, os, re

N_PAT = [re.compile(r'(\d[\d,]{1,6})\s+(?:eligible\s+|evaluable\s+|adult\s+|treatment-naive\s+)?(?:patients|participants|subjects|adults|women|men|children|individuals)\b[^.]{0,80}?\b(?:were|was)\s+(?:randomly assigned|randomi[sz]ed|enrolled|included|recruited|treated|assigned)', re.I),
         re.compile(r'\b(?:enrolled|randomi[sz]ed|randomly assigned|included|recruited|treated)\s+(?:a total of\s+)?(\d[\d,]{1,6})\s+(?:eligible\s+)?(?:patients|participants|subjects|adults|women|men|children|individuals)', re.I),
         re.compile(r'\b(?:a total of|total of)\s+(\d[\d,]{1,6})\s+(?:patients|participants|subjects)', re.I),
         re.compile(r'\(\s*[nN]\s*=\s*(\d[\d,]{1,6})\s*\)')]
PRIMARY = re.compile(r'primary\s+(?:end\s?-?points?|outcomes?|objectives?|endpoint measures?)\s*(?:was|were|is|are|of the (?:study|trial) was|included|:)\s*([^.;]{3,160})', re.I)
HR = re.compile(r'\b(?:HR|hazard ratio)\b[^.;]{0,30}?(?<![\d.])(\d\.\d+)', re.I)
SYN = {'overall survival': 'os', 'os': 'os', 'progression-free survival': 'pfs', 'progression free survival': 'pfs', 'pfs': 'pfs', 'disease-free survival': 'dfs', 'dfs': 'dfs',
       'relapse-free survival': 'rfs', 'recurrence-free survival': 'rfs', 'rfs': 'rfs', 'event-free survival': 'efs', 'efs': 'efs', 'distant metastasis-free survival': 'dmfs', 'dmfs': 'dmfs',
       'objective response rate': 'orr', 'overall response rate': 'orr', 'response rate': 'orr', 'orr': 'orr', 'best overall response': 'orr', 'objective response': 'orr',
       'dose-limiting toxicit': 'dlt', 'dose limiting toxicit': 'dlt', 'dlt': 'dlt', 'maximum tolerated dose': 'mtd', 'mtd': 'mtd', 'recommended phase 2 dose': 'rp2d', 'recommended phase ii dose': 'rp2d', 'rp2d': 'rp2d',
       'safety': 'safety', 'adverse event': 'safety', 'toxicity': 'safety', 'tolerability': 'safety', 'feasibility': 'feasibility', 'pathologic complete response': 'pcr', 'pathological complete response': 'pcr', 'pcr': 'pcr',
       'duration of response': 'dor', 'dor': 'dor', 'quality of life': 'qol', 'qol': 'qol', 'pharmacokinetic': 'pk', 'immune response': 'immuno', 'immunogenicity': 'immuno', 'time to progression': 'ttp', 'ttp': 'ttp',
       'metastasis-free survival': 'mfs', 'local control': 'local control', 'complete response': 'cr', 'cr rate': 'cr', 'melanoma-specific survival': 'mss', 'relapse': 'rfs', 'recurrence': 'rfs', 'progression': 'pfs', 'survival': 'survival'}


def terms(s):
    s = s.lower().replace('–', '-')
    out = set()
    for k, v in SYN.items():
        if re.search(r'(?<![a-z])' + re.escape(k), s):
            out.add(v)
    if 'survival' in out and len(out) > 1:
        out.discard('survival')
    return out


def num(s):
    return int(s.replace(',', ''))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--slice', required=True)
    a = ap.parse_args()
    reg = json.load(open(a.slice))
    abst = json.load(open(os.path.join(a.data, 'abstracts', 'abstracts.json')))
    F = {'enrollment': [], 'primary': [], 'posted_hr': [], 'counts': {}}
    n_pairs = n_n = n_prim = n_hr = 0
    for nct, r in reg.items():
        if r.get('type') != 'INTERVENTIONAL':
            continue
        for ref in r.get('refs', []):
            if ref.get('type') not in ('RESULT', 'DERIVED'):
                continue
            v = abst.get(ref.get('pmid'))
            if not v or len(v.get('abstract', '')) < 100:
                continue
            t = v['abstract']
            if re.search(r'\b(review|meta-analys[ie]s|pooled analysis|systematic)\b', (v.get('title') or '') + ' ' + ' '.join(v.get('pub_types') or []), re.I):
                continue
            n_pairs += 1
            base = {'nct': nct, 'pmid': ref['pmid'], 'pmcid': v.get('pmcid') or '', 'ref_type': ref['type'], 'title': (v.get('title') or '')[:160], 'journal': v.get('journal'), 'year': v.get('year')}
            # enrollment
            ns = []
            for pat in N_PAT:
                ns += [num(m.group(1)) for m in pat.finditer(t)]
            ns = [x for x in ns if 5 <= x <= 100000]
            enr = r.get('enrollment') or {}
            if ns and enr.get('count') and enr.get('type') == 'ACTUAL' and ref['type'] == 'RESULT':
                n_n += 1
                paper_n = max(ns)
                reg_n = int(enr['count'])
                if paper_n > reg_n * 1.05 + 2:
                    F['enrollment'].append({**base, 'paper_n': paper_n, 'registry_actual': reg_n, 'issue': 'abstract reports more patients than the registry says were enrolled'})
                elif paper_n < 0.6 * reg_n and reg_n - paper_n >= 10:
                    F['enrollment'].append({**base, 'paper_n': paper_n, 'registry_actual': reg_n, 'issue': 'abstract reports far fewer patients than the registry enrollment (subset, subgroup or early report?)'})
            # primary endpoint
            m = PRIMARY.search(t)
            prim_reg = [p.get('measure') or '' for p in r.get('primary', [])]
            if m and prim_reg and ref['type'] == 'RESULT':
                n_prim += 1
                ta = terms(m.group(1))
                tr = set()
                for p in prim_reg:
                    tr |= terms(p)
                if ta and tr and not (ta & tr) and not ('survival' in ta and tr & {'os', 'pfs', 'dfs', 'rfs', 'efs', 'dmfs', 'mfs', 'ttp'}):
                    F['primary'].append({**base, 'abstract_primary': m.group(1)[:160], 'registry_primary': [p[:120] for p in prim_reg[:4]], 'abstract_terms': sorted(ta), 'registry_terms': sorted(tr)})
            # posted results vs abstract HR
            res = r.get('results')
            if res and ref['type'] == 'RESULT':
                hrs = [float(x) for x in HR.findall(t)]
                posted = []
                for pm in res.get('primary_measures', []):
                    for an in pm.get('analyses', []):
                        if an.get('param') and 'hazard' in an['param'].lower() and an.get('value'):
                            try:
                                posted.append(float(an['value']))
                            except ValueError:
                                pass
                if hrs and posted:
                    n_hr += 1
                    missing = [h for h in hrs if not any(abs(h - p) <= 0.025 for p in posted)]
                    if missing and len(missing) == len(hrs):
                        F['posted_hr'].append({**base, 'abstract_hr': hrs[:6], 'posted_primary_hr': posted[:6]})
    F['counts'] = {'trial_paper_pairs': n_pairs, 'enrollment_compared': n_n, 'primary_compared': n_prim, 'hr_compared': n_hr}
    od = os.path.join(a.data, 'registry')
    os.makedirs(od, exist_ok=True)
    json.dump(F, open(os.path.join(od, 'findings.json'), 'w'), indent=0)
    print(f"trial-paper pairs {n_pairs}; enrollment compared {n_n} flagged {len(F['enrollment'])}; primary endpoint compared {n_prim} no shared term {len(F['primary'])}; HR compared {n_hr} not among posted {len(F['posted_hr'])}")


if __name__ == '__main__':
    main()
