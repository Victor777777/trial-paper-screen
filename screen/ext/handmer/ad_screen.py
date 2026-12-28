"""grid() only, copied from figure-screen/ad_screen.py (MIT) for seeded_rng.sequences."""
import collections


def grid(tb):
    """Table as a rectangular grid: a cell with colspan/rowspan is copied into every slot it covers, so an N header that spans two
    columns lines up with both. None if the rows still disagree in width (malformed spans)."""
    out, carry = [], {}                                   # carry: column -> (text, rows left) from rowspans above
    for tr in tb.iter('tr'):
        row, col = [], 0
        cells = [c for c in tr if c.tag in ('td', 'th')]
        for c in cells:
            while col in carry:
                t, k = carry[col]; row.append(t); carry[col] = (t, k - 1)
                if k - 1 == 0: del carry[col]
                col += 1
            t = ' '.join(''.join(c.itertext()).split())
            cs = int(c.get('colspan') or 1) if (c.get('colspan') or '1').isdigit() else 1
            rs = int(c.get('rowspan') or 1) if (c.get('rowspan') or '1').isdigit() else 1
            for _ in range(min(cs, 50)):
                row.append(t)
                if rs > 1: carry[col] = (t, rs - 1)
                col += 1
        while col in carry:
            t, k = carry[col]; row.append(t); carry[col] = (t, k - 1)
            if k - 1 == 0: del carry[col]
            col += 1
        out.append(row)
    w = collections.Counter(len(r) for r in out if r)
    if not w: return None
    width = w.most_common(1)[0][0]
    return [r for r in out if len(r) == width]


