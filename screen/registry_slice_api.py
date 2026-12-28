"""Registry records for the trials the inbox papers report, from the public ClinicalTrials.gov API (v2, no key).

For every NCT number found in data/meta/*.json: enrollment (count, type), status, dates, primary outcomes,
posted results (primary outcome measures with their values and the participant-flow STARTED counts), and the
list of inbox papers that cite it with their reference type. Written to --out (registry_slice.json), which
registry_vs_paper.py compares with the abstracts.
"""
import argparse, json, os, time
import requests

API = 'https://clinicaltrials.gov/api/v2/studies/'
UA = {'User-Agent': 'trial-paper-screen/0.1 (research)'}


def slice_record(d):
    ps = d.get('protocolSection', {})
    dm = ps.get('designModule', {})
    om = ps.get('outcomesModule', {})
    sm = ps.get('statusModule', {})
    rec = {'enrollment': dm.get('enrollmentInfo', {}), 'type': dm.get('studyType'), 'allocation': dm.get('designInfo', {}).get('allocation'), 'phases': dm.get('phases', []),
           'status': sm.get('overallStatus'), 'start': (sm.get('startDateStruct') or {}).get('date'), 'completion': (sm.get('primaryCompletionDateStruct') or {}).get('date'),
           'primary': [{'measure': o.get('measure'), 'timeFrame': o.get('timeFrame')} for o in om.get('primaryOutcomes', [])],
           'secondary_n': len(om.get('secondaryOutcomes', [])), 'has_results': bool(d.get('hasResults')), 'title': (ps.get('identificationModule') or {}).get('briefTitle')}
    rs = d.get('resultsSection')
    if rs:
        flow = rs.get('participantFlowModule', {})
        started = []
        for per in flow.get('periods', [])[:1]:
            for ms in per.get('milestones', []):
                if ms.get('type') == 'STARTED':
                    started = [int(x['numSubjects']) for x in ms.get('achievements', []) if str(x.get('numSubjects', '')).isdigit()]
        meas = []
        for m in rs.get('outcomeMeasuresModule', {}).get('outcomeMeasures', []):
            if m.get('type') != 'PRIMARY':
                continue
            vals = []
            for c in m.get('classes', []):
                for cat in c.get('categories', []):
                    for x in cat.get('measurements', []):
                        vals.append({'group': x.get('groupId'), 'value': x.get('value'), 'spread': x.get('spread'), 'lower': x.get('lowerLimit'), 'upper': x.get('upperLimit')})
            analyses = [{'param': an.get('paramType'), 'value': an.get('paramValue'), 'ci_lower': an.get('ciLowerLimit'), 'ci_upper': an.get('ciUpperLimit'), 'p': an.get('pValue')} for an in m.get('analyses', [])]
            meas.append({'title': m.get('title'), 'param': m.get('paramType'), 'unit': m.get('unitOfMeasure'), 'timeFrame': m.get('timeFrame'), 'groups': [g.get('title') for g in m.get('groups', [])],
                         'denoms': [c.get('value') for dn in m.get('denoms', []) for c in dn.get('counts', [])], 'values': vals[:12], 'analyses': analyses[:6]})
        rec['results'] = {'started': started, 'primary_measures': meas}
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--sleep', type=float, default=0.3)
    a = ap.parse_args()
    refs = {}
    for fn in os.listdir(os.path.join(a.data, 'meta')):
        m = json.load(open(os.path.join(a.data, 'meta', fn)))
        for nct in m.get('ncts', []):
            for t in m.get('ref_types') or ['RESULT']:
                refs.setdefault(nct, []).append({'pmid': m['pmid'], 'type': t})
    out = json.load(open(a.out)) if os.path.exists(a.out) else {}
    fetched = failed = 0
    for nct in sorted(refs):
        if nct in out:
            out[nct]['refs'] = refs[nct]
            continue
        try:
            r = requests.get(API + nct, params={'format': 'json'}, headers=UA, timeout=60)
            if r.status_code != 200:
                failed += 1
                continue
            rec = slice_record(r.json())
        except Exception:
            failed += 1
            continue
        rec['refs'] = refs[nct]
        out[nct] = rec
        fetched += 1
        time.sleep(a.sleep)
    json.dump(out, open(a.out, 'w'))
    print(f'trials {len(out)} (fetched now {fetched}, failed {failed}); with posted results {sum(1 for r in out.values() if r.get("results"))}')


if __name__ == '__main__':
    main()
