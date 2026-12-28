"""Gel and western blot checks (no model calls at this stage).

Gel-like panels: grey (low colour saturation), a dominant background level, and several dark (or light,
on a dark gel) elongated blobs, the bands. For each:
  seam        a vertical splice line: the background level or noise changes abruptly between neighbouring
              columns and a vertical edge runs through most of the background rows at that column
  band_dup    two bands in the same paper whose pixels match after resizing (normalised cross-correlation
              >= --ncc, mirrored too) although they sit at different places; genuine bands look alike
              but their noise does not repeat
Output: data/blots/candidates.json (+ composites with the boxed bands / the seam line) and data/blots/panels.json
"""
import argparse, json, os
import cv2
import numpy as np

BAND_SHAPE = (64, 16)   # w, h after resize


def strips(g):
    """Candidate blot strips: solid non-white rectangles inside the panel, plus the panel itself when it is not white-backed."""
    out = []
    H, W = g.shape
    out.append((0, 0, W, H))
    nonwhite = (g < 240).astype(np.uint8)
    nonwhite = cv2.morphologyEx(nonwhite, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(nonwhite, connectivity=8)
    for i in range(1, n):
        x, y, w, h, area = st[i]
        if w < 40 or h < 10 or w / h < 0.6 or area / (w * h) < 0.7 or (w >= 0.95 * W and h >= 0.95 * H):
            continue
        out.append((int(x), int(y), int(w), int(h)))
    return out


def gel_strip(g, rect):
    """Bands inside one strip: soft-edged blobs with grain, on a grainy background of one dominant level."""
    x0, y0, w0, h0 = rect
    s = g[y0:y0 + h0, x0:x0 + w0]
    # background level: the bulk of the strip away from its frame; bands are the darker minority on a light gel
    # (the lighter minority on a dark gel), so a high (low) percentile of the inset is the background
    inset = s[3:-3, 3:-3] if min(s.shape) > 12 else s
    light = float(np.median(inset)) > 128
    mode = int(np.percentile(inset, 90 if light else 10))
    if mode >= 250 or (not light and mode <= 5):
        return None          # white paper (a drawing) or pure black
    dark_gel = not light
    diff = (mode - s.astype(int)) if not dark_gel else (s.astype(int) - mode)
    mask = (diff > 35).astype(np.uint8)
    mask[:2, :] = mask[-2:, :] = 0
    mask[:, :2] = mask[:, -2:] = 0          # the strip's drawn frame is not a band
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    far = cv2.erode((mask == 0).astype(np.uint8), np.ones((7, 7), np.uint8)) == 1
    far[:4, :] = far[-4:, :] = False
    far[:, :4] = far[:, -4:] = False        # the frame itself is not background
    if far.sum() < 0.08 * s.size:
        return None
    noise = float(np.abs(s[far].astype(np.float32) - cv2.medianBlur(s, 5)[far]).mean())
    if not 0.25 <= noise <= 10.0:
        return None
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    gm = cv2.magnitude(cv2.Sobel(s, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(s, cv2.CV_32F, 0, 1, ksize=3))
    bands, other_area = [], 0
    for i in range(1, n):
        x, y, w, h, area = st[i]
        if area < 30 or (area / (w * h) >= 0.95 and (h <= 3 or w <= 3)):
            continue           # specks and drawn rules
        ok = not (area < 36 or w < 10 or h < 3 or h > 0.8 * h0 or w / h < 1.3 or w > 0.95 * w0 or area / (w * h) < 0.35)
        if ok and h < 8:
            blob = lab[y:y + h, x:x + w] == i
            ok = abs(float(s[y:y + h, x:x + w][blob].mean()) - mode) >= 25     # too thin for an edge test
        elif ok:
            blob = lab[y:y + h, x:x + w] == i
            inside = s[y:y + h, x:x + w][blob].astype(np.float32)
            contrast = abs(float(inside.mean()) - mode)
            ring = cv2.dilate(blob.astype(np.uint8), np.ones((3, 3), np.uint8)) - cv2.erode(blob.astype(np.uint8), np.ones((3, 3), np.uint8))
            edge = float(gm[y:y + h, x:x + w][ring == 1].mean()) / 4.0 if ring.sum() else 1e9
            ok = contrast >= 25 and edge / contrast <= 0.6
        if ok:
            bands.append((int(x + x0), int(y + y0), int(w), int(h), int(i)))
        else:
            other_area += int(area)
    if not bands or other_area > 1.0 * sum(b[2] * b[3] for b in bands) or len(bands) > 40:
        return None       # a micrograph or a drawing: blobs of every shape, or far too many
    if not bands:
        return None
    return {'rect': rect, 'mode': mode, 'dark': dark_gel, 'noise': round(noise, 2), 'bands': bands, 'mask': mask}


def gel_like(bgr):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    if hsv[..., 1].mean() > 30:
        return None
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    found = []
    for rect in strips(g):
        r = gel_strip(g, rect)
        if r:
            found.append(r)
    bands = [b for r in found for b in r['bands']]
    if len(bands) < 2:
        return None
    # text panels: many letter-sized dark blobs
    n, lab, st, _ = cv2.connectedComponentsWithStats((g < 120).astype(np.uint8), connectivity=8)
    letters = int(((st[1:, 3] >= 6) & (st[1:, 3] <= 60) & (st[1:, 2] / np.maximum(1, st[1:, 3]) >= 0.2) & (st[1:, 2] / np.maximum(1, st[1:, 3]) <= 2.5) & (st[1:, 4] < 2500)).sum())
    if letters > max(15, 4 * len(bands)):
        return None
    return {'gray': g, 'strips': found, 'bands': bands, 'bg_noise': round(float(np.mean([r['noise'] for r in found])), 2)}


def seams(info):
    out = []
    for r in info['strips']:
        x0, y0, w0, h0 = r['rect']
        if w0 < 80 or h0 < 12:
            continue
        g = info['gray'][y0:y0 + h0, x0:x0 + w0].astype(np.float32)
        bg = cv2.dilate(r['mask'], np.ones((5, 11), np.uint8)) == 0
        H, W = g.shape
        col_mean = np.array([g[:, x][bg[:, x]].mean() if bg[:, x].sum() >= 0.3 * H else np.nan for x in range(W)])
        col_std = np.array([g[:, x][bg[:, x]].std() if bg[:, x].sum() >= 0.3 * H else np.nan for x in range(W)])
        sob = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3))
        k = 4
        hits = []
        for x in range(k + 3, W - k - 3):
            L = col_mean[x - k - 1:x - 1]
            R = col_mean[x + 1:x + k + 1]
            if np.isnan(L).any() or np.isnan(R).any():
                continue
            jump = abs(R.mean() - L.mean())
            sL, sR = np.nanmean(col_std[x - k - 1:x - 1]), np.nanmean(col_std[x + 1:x + k + 1])
            noise_ratio = max(sL, sR) / (min(sL, sR) + 0.5)
            colbg = bg[:, x]
            edge_share = float((sob[:, x][colbg] > 20).mean()) if colbg.sum() else 0.0
            if (jump >= 8 or noise_ratio >= 2.0) and edge_share >= 0.6:
                hits.append({'x': int(x + x0), 'jump': round(float(jump), 1), 'noise_ratio': round(float(noise_ratio), 2), 'edge_share': round(edge_share, 2), 'strip': list(r['rect'])})
        merged = []
        for s in hits:
            if merged and s['x'] - merged[-1]['x'] <= 3:
                if s['edge_share'] > merged[-1]['edge_share']:
                    merged[-1] = s
            else:
                merged.append(s)
        out += merged[:4]
    return out[:8]


def band_vec(g, b, flip=False):
    x, y, w, h = b[:4]
    crop = g[max(0, y - 1): y + h + 1, max(0, x - 1): x + w + 1]
    if flip:
        crop = crop[:, ::-1]
    v = cv2.resize(crop, BAND_SHAPE, interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    v -= v.mean()
    n = np.linalg.norm(v)
    return v / n if n > 1e-6 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--ncc', type=float, default=0.965)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    index = json.load(open(os.path.join(a.data, 'panels', 'index.json')))
    od = os.path.join(a.data, 'blots')
    os.makedirs(od, exist_ok=True)
    gels = []
    by_paper = {}
    for i, p in enumerate(index):
        if a.limit and i >= a.limit:
            break
        if p['w'] < 100 or p['h'] < 40:
            continue
        bgr = cv2.imread(p['file'], cv2.IMREAD_COLOR)
        if bgr is None:
            continue
        info = gel_like(bgr)
        if not info:
            continue
        g = info['gray']
        rec = {'panel': p['id'], 'pmcid': p['pmcid'], 'href': p['href'], 'file': p['file'], 'w': g.shape[1], 'h': g.shape[0], 'n_strips': len(info['strips']), 'n_bands': len(info['bands']), 'bg_noise': info['bg_noise'], 'seams': seams(info)}
        gels.append(rec)
        vecs = []
        for b in info['bands']:
            v = band_vec(g, b)
            vm = band_vec(g, b, True)
            if v is not None and vm is not None:
                vecs.append((b, v, vm))
        by_paper.setdefault(p['pmcid'], []).append((len(gels) - 1, vecs))
        if i % 2000 == 0:
            print(f'  {i}/{len(index)} panels, gel-like {len(gels)}', flush=True)
    json.dump(gels, open(os.path.join(od, 'panels.json'), 'w'), indent=0)
    cands = []
    # seams
    for gi, rec in enumerate(gels):
        for s in rec['seams']:
            img = cv2.imread(rec['file'])
            sx, sy, sw, sh = s['strip']
            cv2.line(img, (s['x'], max(0, sy - 4)), (s['x'], min(img.shape[0] - 1, sy + sh + 4)), (0, 0, 255), 1)
            png = os.path.join(od, f'seam_{len(cands):05d}.png')
            cv2.imwrite(png, img)
            cands.append({'key': f"{rec['panel']}|seam|{s['x']}", 'kind': 'seam', 'panel': rec['panel'], 'pmcid': rec['pmcid'], 'href': rec['href'], 'x': s['x'], 'jump': s['jump'], 'noise_ratio': s['noise_ratio'], 'edge_share': s['edge_share'], 'composite': png})
    # duplicated bands within a paper
    for pmcid, items in by_paper.items():
        flat = [(gi, b, v, vm) for gi, vecs in items for (b, v, vm) in vecs]
        if len(flat) < 2:
            continue
        V = np.array([f[2] for f in flat])
        VM = np.array([f[3] for f in flat])
        S = V @ V.T
        SM = V @ VM.T
        for i in range(len(flat)):
            for j in range(i + 1, len(flat)):
                for variant, s in (('same', S[i, j]), ('mirror', SM[i, j])):
                    if s < a.ncc:
                        continue
                    gi, bi = flat[i][0], flat[i][1]
                    gj, bj = flat[j][0], flat[j][1]
                    # size ratio of the originals should be plausible
                    r = (bi[2] * bi[3]) / max(1, bj[2] * bj[3])
                    if not 0.5 <= r <= 2.0:
                        continue
                    if gi == gj and abs(bi[0] - bj[0]) < 4 and abs(bi[1] - bj[1]) < 4:
                        continue
                    png = os.path.join(od, f'band_{len(cands):05d}.png')
                    if gi == gj:
                        img = cv2.imread(gels[gi]['file'])
                        for b, col in ((bi, (0, 0, 255)), (bj, (255, 0, 0))):
                            cv2.rectangle(img, (b[0] - 3, b[1] - 3), (b[0] + b[2] + 3, b[1] + b[3] + 3), col, 1)
                        cv2.imwrite(png, img)
                    else:
                        ia, ib = cv2.imread(gels[gi]['file']), cv2.imread(gels[gj]['file'])
                        cv2.rectangle(ia, (bi[0] - 3, bi[1] - 3), (bi[0] + bi[2] + 3, bi[1] + bi[3] + 3), (0, 0, 255), 1)
                        cv2.rectangle(ib, (bj[0] - 3, bj[1] - 3), (bj[0] + bj[2] + 3, bj[1] + bj[3] + 3), (255, 0, 0), 1)
                        h = max(ia.shape[0], ib.shape[0])
                        pad = lambda im: np.vstack([im, np.full((h - im.shape[0], im.shape[1], 3), 255, np.uint8)]) if im.shape[0] < h else im
                        cv2.imwrite(png, np.hstack([pad(ia), np.full((h, 16, 3), 200, np.uint8), pad(ib)]))
                    cands.append({'key': f"{gels[gi]['panel']}|{bi[:4]}|{gels[gj]['panel']}|{bj[:4]}|{variant}", 'kind': 'band_dup', 'pmcid': pmcid, 'panel_a': gels[gi]['panel'], 'panel_b': gels[gj]['panel'],
                                  'band_a': list(bi[:4]), 'band_b': list(bj[:4]), 'ncc': round(float(s), 3), 'variant': variant, 'same_panel': gi == gj, 'composite': png})
    json.dump(cands, open(os.path.join(od, 'candidates.json'), 'w'), indent=0)
    print(f"gel-like panels {len(gels)} in {len(by_paper)} papers; seams {sum(1 for c in cands if c['kind'] == 'seam')}; band duplicates {sum(1 for c in cands if c['kind'] == 'band_dup')}")


if __name__ == '__main__':
    main()
