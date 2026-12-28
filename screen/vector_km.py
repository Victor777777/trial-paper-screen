"""Kaplan-Meier curves read from the PDF's own vector drawing (no pixels, no model calls).

For every article PDF in data/pdf: line segments are joined into paths; a path that steps down
monotonically (horizontal runs joined by vertical drops) is a survival curve. Around it the axes are
found and calibrated from the numeric tick labels, censor ticks are counted, and the "number at risk"
rows under the plot are read.

Per curve: steps (drops), censor marks, median in axis units (where the curve crosses 50%), start value.
Checks:
  km_dup          the same step pattern (relative drop sizes and spacings) in two figures or two papers
  drops_over_n    more drops than the largest number at risk printed under the plot
  median_text     medians stated in the page text or caption vs medians read from the curves (same unit)
Output: data/km/curves.json, data/km/findings.json, data/km/candidates.json (+ composites) for the judge
"""
import argparse, collections, json, math, os, re
import pymupdf

NUMW = re.compile(r'^[-−–]?\d+(?:[.,]\d+)?%?$')
MEDIAN = re.compile(r'median\s+(?:(overall|progression[- ]free|disease[- ]free|relapse[- ]free|recurrence[- ]free|event[- ]free|metastasis[- ]free|distant metastasis[- ]free)\s+survival|(OS|PFS|DFS|RFS|EFS|DMFS|MFS|TTP|DOR|duration of response))\b[^.]{0,160}?(\d+(?:\.\d+)?)\s*(months?|mo\b|weeks?|wks?|years?|yrs?|days?)', re.I)
UNIT = {'month': 'months', 'months': 'months', 'mo': 'months', 'week': 'weeks', 'weeks': 'weeks', 'wk': 'weeks', 'wks': 'weeks', 'year': 'years', 'years': 'years', 'yr': 'years', 'yrs': 'years', 'day': 'days', 'days': 'days'}


def num(w):
    w = w.replace('−', '-').replace('–', '-').replace(',', '.').rstrip('%')
    try:
        return float(w)
    except ValueError:
        return None


def segments(page):
    out = []
    for di, d in enumerate(page.get_drawings()):
        col = d.get('color')
        col = tuple(round(c, 2) for c in col) if col else None
        w = d.get('width') or 0
        for it in d['items']:
            if it[0] == 'l':
                p, q = it[1], it[2]
                out.append((p.x, p.y, q.x, q.y, col, w, di))
            elif it[0] == 're':
                r = it[1]
                if r.width < 0.6 or r.height < 0.6:   # hairline rectangles are drawn lines
                    out.append((r.x0, (r.y0 + r.y1) / 2, r.x1, (r.y0 + r.y1) / 2, col, max(r.height, w), di) if r.height < 0.6
                               else ((r.x0 + r.x1) / 2, r.y0, (r.x0 + r.x1) / 2, r.y1, col, max(r.width, w), di))
    return out


def components(segs):
    """Join segments sharing an endpoint (0.35 pt) and a colour."""
    key = lambda x, y, c: (round(x * 3), round(y * 3), c)
    parent = list(range(len(segs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    ends = {}
    for i, s in enumerate(segs):
        for (x, y) in ((s[0], s[1]), (s[2], s[3])):
            k = key(x, y, s[4])
            if k in ends:
                parent[find(i)] = find(ends[k])
            else:
                ends[k] = i
    groups = collections.defaultdict(list)
    for i in range(len(segs)):
        groups[find(i)].append(segs[i])
    return list(groups.values())


def as_curve(comp):
    """A step-down curve: horizontals sorted by x with non-decreasing page y (survival falls), joined by verticals."""
    H = [s for s in comp if abs(s[3] - s[1]) < 0.3 and abs(s[2] - s[0]) >= 0.3]
    V = [s for s in comp if abs(s[2] - s[0]) < 0.3 and abs(s[3] - s[1]) >= 0.3]
    O = [s for s in comp if not (abs(s[3] - s[1]) < 0.3 or abs(s[2] - s[0]) < 0.3)]
    if len(H) < 5 or len(V) < 4 or len(O) > 0.2 * len(comp):
        return None
    H.sort(key=lambda s: min(s[0], s[2]))
    ys = [s[1] for s in H]
    bad = sum(1 for a, b in zip(ys, ys[1:]) if b < a - 0.3)
    if bad > 0.1 * len(ys):
        return None
    xs = [min(s[0], s[2]) for s in H] + [max(s[0], s[2]) for s in H]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(max(s[1], s[3]) for s in V)
    if x1 - x0 < 50 or y1 - y0 < 8:
        return None
    # steps: distinct drops, merging verticals that touch
    drops = sorted((min(s[1], s[3]), max(s[1], s[3]), s[0]) for s in V if max(s[1], s[3]) - min(s[1], s[3]) >= 0.3)
    merged = []
    for a, b, x in drops:
        if merged and abs(merged[-1][2] - x) < 0.3 and a <= merged[-1][1] + 0.3:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b), x)
        else:
            merged.append((a, b, x))
    return {'x0': x0, 'x1': x1, 'y0': y0, 'y1': y1, 'color': comp[0][4], 'width': comp[0][5],
            'runs': [(min(s[0], s[2]), max(s[0], s[2]), s[1]) for s in H], 'drops': [(x, a, b) for a, b, x in merged]}


def axes(curve, segs):
    cx0, cx1, cy0, cy1 = curve['x0'], curve['x1'], curve['y0'], curve['y1']
    w, h = cx1 - cx0, cy1 - cy0
    xa = ya = None
    for s in segs:
        if abs(s[3] - s[1]) < 0.3 and abs(s[2] - s[0]) >= 0.7 * w and min(s[0], s[2]) <= cx0 + 0.15 * w and s[1] >= cy1 - 2 and s[1] <= cy1 + 0.6 * h + 20:
            if xa is None or s[1] < xa[1]:
                xa = s
        if abs(s[2] - s[0]) < 0.3 and abs(s[3] - s[1]) >= 0.7 * h and s[0] <= cx0 + 2 and s[0] >= cx0 - 0.5 * w - 20 and min(s[1], s[3]) <= cy0 + 0.3 * h:
            if ya is None or s[0] > ya[0]:
                ya = s
    return xa, ya


def fit(pairs):
    """value = a * coord + b, least squares; needs 3 points and a tight fit."""
    if len(pairs) < 3:
        return None
    xs = [p[0] for p in pairs]
    vs = [p[1] for p in pairs]
    n = len(xs)
    mx, mv = sum(xs) / n, sum(vs) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    a = sum((x - mx) * (v - mv) for x, v in zip(xs, vs)) / sxx
    b = mv - a * mx
    ss_res = sum((v - (a * x + b)) ** 2 for x, v in zip(xs, vs))
    ss_tot = sum((v - mv) ** 2 for v in vs) or 1e-9
    if 1 - ss_res / ss_tot < 0.999 or a == 0:
        return None
    return a, b


def calibrate(curve, xa, ya, words):
    cal = {}
    if xa is not None:
        lo, hi = min(xa[0], xa[2]) - 12, max(xa[0], xa[2]) + 12
        pts = []
        for w in words:
            v = num(w[4]) if NUMW.match(w[4]) else None
            if v is None:
                continue
            cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
            if lo <= cx <= hi and xa[1] + 0.5 <= cy <= xa[1] + 18:
                pts.append((cx, v))
        pts = sorted(set(pts))
        f = fit(pts)
        if f and f[0] > 0:
            cal['x'] = f
        # unit word under the tick labels
        unit = None
        for w in words:
            cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
            if lo <= cx <= hi and xa[1] + 8 <= cy <= xa[1] + 40:
                m = re.search(r'\b(months?|weeks?|years?|days?)\b', w[4], re.I)
                if m:
                    unit = UNIT.get(m.group(1).lower())
        if unit:
            cal['x_unit'] = unit
    if ya is not None:
        lo, hi = min(ya[1], ya[3]) - 6, max(ya[1], ya[3]) + 6
        pts = []
        for w in words:
            v = num(w[4]) if NUMW.match(w[4]) else None
            if v is None:
                continue
            cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
            if ya[0] - 45 <= cx <= ya[0] - 0.5 and lo <= cy <= hi:
                pts.append((cy, v))
        pts = sorted(set(pts))
        f = fit(pts)
        if f and f[0] < 0:
            top = max(v for _, v in pts)
            cal['y'] = (f, 100.0 if top > 1.5 else 1.0)
    return cal


def at_risk(curve, xa, words):
    """Rows of integers under the x axis: the number-at-risk table. Returns the first integer of each row."""
    if xa is None:
        return []
    lo, hi = min(xa[0], xa[2]) - 40, max(xa[0], xa[2]) + 40
    rows = collections.defaultdict(list)
    for w in words:
        if not re.match(r'^\d{1,5}$', w[4]):
            continue
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        if lo <= cx <= hi and xa[1] + 18 <= cy <= xa[1] + 160:
            rows[round(cy / 2.5)].append((cx, int(w[4])))
    out = []
    for k, v in rows.items():
        if len(v) >= 3:
            v.sort()
            out.append(v[0][1])
    return out


def signature(curve, n=15):
    d = curve['drops'][:n]
    if len(d) < 8:
        return None
    xs = [x for x, _, _ in d]
    span = xs[-1] - xs[0]
    tot = sum(b - a for _, a, b in d)
    if span <= 0 or tot <= 0:
        return None
    return tuple(round((x - xs[0]) / span, 3) for x in xs) + tuple(round((b - a) / tot, 3) for _, a, b in d)


def analyse_pdf(pdf_path, captions):
    doc = pymupdf.open(pdf_path)
    curves = []
    page_text = {}
    for pn, page in enumerate(doc):
        try:
            segs = segments(page)
        except Exception:
            continue
        if len(segs) < 20:
            continue
        words = page.get_text('words')
        page_text[pn] = page.get_text()
        comps = components(segs)
        found = []
        for comp in comps:
            c = as_curve(comp)
            if c:
                found.append(c)
        if not found:
            continue
        # verticals not part of any curve, short: censor ticks
        curve_ids = set()
        for c in found:
            for r in c['runs']:
                curve_ids.add(round(r[2] * 3))
        shorts = [s for s in segs if abs(s[2] - s[0]) < 0.3 and 0.3 <= abs(s[3] - s[1]) <= 7]
        for c in found:
            xa, ya = axes(c, segs)
            cal = calibrate(c, xa, ya, words)
            cens = 0
            for s in shorts:
                if c['x0'] - 1 <= s[0] <= c['x1'] + 1:
                    ymid = (s[1] + s[3]) / 2
                    # y of the curve at x
                    yc = next((r[2] for r in c['runs'] if r[0] - 0.5 <= s[0] <= r[1] + 0.5), None)
                    if yc is not None and abs(yc - ymid) <= 2.5 and (s[4] == c['color'] or s[4] is None):
                        cens += 1
            rec = {'pdf': os.path.basename(pdf_path), 'page': pn + 1, 'bbox': [round(c['x0'], 1), round(c['y0'], 1), round(c['x1'], 1), round(c['y1'], 1)],
                   'color': c['color'], 'steps': len(c['drops']), 'censors': cens, 'n_at_risk_rows': at_risk(c, xa, words), 'calibrated': {k: True for k in cal}}
            if 'x_unit' in cal:
                rec['x_unit'] = cal['x_unit']
            if 'y' in cal:
                (a, b), scale = cal['y']
                frac = lambda y: (a * y + b) / scale
                rec['start'] = round(frac(c['runs'][0][2]), 3)
                # median: first x where the curve is at or below 0.5
                med_x = None
                for (x0, x1, y) in c['runs']:
                    if frac(y) <= 0.5:
                        med_x = x0
                        break
                if med_x is not None and 'x' in cal:
                    ax, bx = cal['x']
                    rec['median'] = round(ax * med_x + bx, 2)
                if 'x' in cal:
                    ax, bx = cal['x']
                    rec['x_range'] = [round(ax * c['x0'] + bx, 2), round(ax * c['x1'] + bx, 2)]
            sig = signature(c)
            rec['sig'] = hash(sig) if sig else None
            rec['sig_len'] = len(c['drops'][:15]) if sig else 0
            curves.append(rec)
    doc.close()
    # medians stated in the text of pages that carry curves, plus captions
    texts = []
    for pn, t in page_text.items():
        for m in MEDIAN.finditer(' '.join(t.split())):
            texts.append({'page': pn + 1, 'what': (m.group(1) or m.group(2) or '').lower(), 'value': float(m.group(3)), 'unit': UNIT.get(m.group(4).lower().rstrip('.'), m.group(4).lower()), 'context': m.group(0)[:200]})
    for cap in captions:
        for m in MEDIAN.finditer(cap):
            texts.append({'page': 0, 'what': (m.group(1) or m.group(2) or '').lower(), 'value': float(m.group(3)), 'unit': UNIT.get(m.group(4).lower().rstrip('.'), m.group(4).lower()), 'context': m.group(0)[:200]})
    return curves, texts


def composite(pdf_dir, ca, cb, out):
    ims = []
    for c in (ca, cb):
        doc = pymupdf.open(os.path.join(pdf_dir, c['pdf']))
        page = doc[c['page'] - 1]
        r = pymupdf.Rect(*c['bbox']) + (-60, -30, 30, 110)
        pix = page.get_pixmap(clip=r & page.rect, dpi=110)
        ims.append(pix)
        doc.close()
    from PIL import Image
    pil = [Image.frombytes('RGB', (p.width, p.height), p.samples) for p in ims]
    h = max(i.height for i in pil)
    W = sum(i.width for i in pil) + 20
    canvas = Image.new('RGB', (W, h), 'white')
    x = 0
    for i in pil:
        canvas.paste(i, (x, 0))
        x += i.width + 20
    canvas.save(out)


KM_PROMPT = """Two Kaplan-Meier style survival curves from published figures (left and right). An automated reader of the PDF's vector drawing found that both curves have the same step pattern: the same relative spacing of the drops and the same relative drop sizes over the first {n} steps.
Left: paper {pa}, page {pga}. Right: paper {pb}, page {pgb}. Same paper: {same}. Left caption excerpt: {ca} Right caption excerpt: {cb}
Answer in JSON only with keys:
"same_curve": "yes" | "partial" | "no"  (yes = the same survival data drawn twice, whatever the axis labels and colours)
"confidence": 0 to 1
"labels_differ": "yes" | "no" | "unclear"  (do the labels or captions say these are different arms, endpoints, populations or trials?)
"innocent_explanation": one sentence (same arm shown in two panels or papers of one trial, pooled analysis reprinted, overall curve repeated as reference) or "none apparent"
"note": one short sentence for a human reviewer"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    D = a.data
    pdf_dir = os.path.join(D, 'pdf')
    od = os.path.join(D, 'km')
    os.makedirs(od, exist_ok=True)
    metas = {}
    for fn in os.listdir(os.path.join(D, 'meta')):
        m = json.load(open(os.path.join(D, 'meta', fn)))
        metas[m['pmcid']] = m
    pdfs = sorted(f for f in os.listdir(pdf_dir) if f.endswith('.pdf'))
    if a.limit:
        pdfs = pdfs[:a.limit]
    curves, medians_text = [], {}
    for i, f in enumerate(pdfs):
        pid = f[:-4]
        caps = [x.get('caption') or '' for x in metas.get(pid, {}).get('figs', [])]
        try:
            cs, ts = analyse_pdf(os.path.join(pdf_dir, f), caps)
        except Exception as e:
            print('  error', f, str(e)[:80], flush=True)
            continue
        for c in cs:
            c['pmcid'] = pid
        curves += cs
        if ts:
            medians_text[pid] = ts
        if i % 100 == 0:
            print(f'  {i}/{len(pdfs)} pdfs, curves {len(curves)}', flush=True)
    json.dump(curves, open(os.path.join(od, 'curves.json'), 'w'), indent=0)
    F = {'km_dup': [], 'drops_over_n': [], 'median_text': [], 'counts': {'pdfs': len(pdfs), 'curves': len(curves), 'calibrated_xy': sum(1 for c in curves if c.get('median') is not None or ('x' in c['calibrated'] and 'y' in c['calibrated']))}}
    # duplicates by signature
    by_sig = collections.defaultdict(list)
    for c in curves:
        if c['sig'] is not None and c['sig_len'] >= 10:
            by_sig[c['sig']].append(c)
    cands = []
    for sig, L in by_sig.items():
        if len(L) < 2:
            continue
        for x in range(len(L)):
            for y in range(x + 1, len(L)):
                ca, cb = L[x], L[y]
                same_fig = ca['pmcid'] == cb['pmcid'] and ca['page'] == cb['page']
                item = {'a': ca, 'b': cb, 'same_paper': ca['pmcid'] == cb['pmcid'], 'same_page': same_fig, 'steps': ca['sig_len']}
                F['km_dup'].append(item)
                if same_fig:
                    continue   # the same arm in two panels of one figure is the common, declared case; listed, not judged
                png = os.path.join(od, f'dup_{len(cands):04d}.png')
                try:
                    composite(pdf_dir, ca, cb, png)
                except Exception:
                    continue
                capa = ' '.join((x.get('caption') or '')[:200] for x in metas.get(ca['pmcid'], {}).get('figs', [])[:1])
                capb = ' '.join((x.get('caption') or '')[:200] for x in metas.get(cb['pmcid'], {}).get('figs', [])[:1])
                cands.append({'key': f"{ca['pmcid']}:{ca['page']}:{ca['bbox']}|{cb['pmcid']}:{cb['page']}:{cb['bbox']}", 'composite': png, 'kind': 'km_dup',
                              'a': f"{ca['pmcid']} p{ca['page']}", 'b': f"{cb['pmcid']} p{cb['page']}", 'same_paper': item['same_paper'],
                              'prompt': KM_PROMPT.format(n=ca['sig_len'], pa=ca['pmcid'], pga=ca['page'], pb=cb['pmcid'], pgb=cb['page'], same='yes' if item['same_paper'] else 'no', ca=capa, cb=capb),
                              'answer_key': 'same_curve'})
    json.dump(cands, open(os.path.join(od, 'candidates.json'), 'w'), indent=0)
    for c in curves:
        rows = c.get('n_at_risk_rows') or []
        if rows and c['steps'] > max(rows):
            F['drops_over_n'].append({'pmcid': c['pmcid'], 'page': c['page'], 'steps': c['steps'], 'max_at_risk': max(rows), 'bbox': c['bbox']})
    for pid, ts in medians_text.items():
        cs = [c for c in curves if c['pmcid'] == pid and c.get('median') is not None and c.get('x_unit')]
        if not cs:
            continue
        for t in ts:
            same_unit = [c for c in cs if c['x_unit'] == t['unit'] and (t['page'] == 0 or c['page'] == t['page'])]
            if not same_unit:
                continue
            best = min(same_unit, key=lambda c: abs(c['median'] - t['value']))
            gap = abs(best['median'] - t['value'])
            if gap > max(1.0, 0.15 * t['value']):
                F['median_text'].append({'pmcid': pid, 'text': t, 'closest_curve_median': best['median'], 'curve_page': best['page'], 'curve_medians_same_unit': sorted(round(c['median'], 1) for c in same_unit)})
    json.dump(F, open(os.path.join(od, 'findings.json'), 'w'), indent=0, default=float)
    print(f"pdfs {len(pdfs)}; curves {len(curves)} (calibrated with a median {sum(1 for c in curves if c.get('median') is not None)}); "
          f"km_dup pairs {len(F['km_dup'])} (across figures/papers, judged: {len(cands)}); drops>n {len(F['drops_over_n'])}; median text vs curve {len(F['median_text'])}")


if __name__ == '__main__':
    main()
