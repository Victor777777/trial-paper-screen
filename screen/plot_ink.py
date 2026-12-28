"""Repeated curve ink in plots (after Handmer's plot_forensics, MIT; CPU OpenCV port).

A measured curve carries noise and noise does not repeat: two traces whose wiggles coincide are one
measurement, however the axes were relabelled or rescaled. For every plot-like panel (near-white share
>= 0.55) the ink is reduced to curves only: pixels darker than 200, straight runs of 41 px or more
(axes, frames, gridlines) removed by morphological opening, small components (glyphs, ticks, markers)
dropped. SIFT on the curve ink; a global FLANN index over all panels; pairs verified with a RANSAC full
affine (independent x and y scale, no rotation or shear), at least --min-inliers inliers spread over
--min-xspread px along the curve on both sides. Within one panel a shifted copy (>= 40 px) is a clone.
Output: data/plots/candidates.json (+ composites), same keys as data/matches for the judge in pairs mode.
"""
import argparse, json, math, os
import cv2
import numpy as np

MAX_SIDE = 1200
INK = 200
LINE = 41
MIN_COMP = 45
SELF_GAP = 40


def curve_ink(gray):
    """Curve ink, plus a verdict on text-like panels (most ink components are letter-sized) and a glyph map."""
    ink = (gray < INK).astype(np.uint8)
    lines = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, LINE), np.uint8)) | cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((LINE, 1), np.uint8))
    ink &= 1 - cv2.dilate(lines, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    big = np.maximum(st[1:, 2], st[1:, 3]) >= MIN_COMP
    keep = np.zeros(n, np.uint8)
    keep[1:] = big
    small = (np.maximum(st[1:, 2], st[1:, 3]) < MIN_COMP) & (np.maximum(st[1:, 2], st[1:, 3]) >= 6)
    glyph = np.zeros(gray.shape, np.uint8)
    cx = (st[1:, 0] + st[1:, 2] // 2)[small]
    cy = (st[1:, 1] + st[1:, 3] // 2)[small]
    glyph[cy, cx] = 1
    # letter-like big components: height 20-90 px and squarish; a text block is mostly those
    letters = ((st[1:, 3] >= 20) & (st[1:, 3] <= 90) & (st[1:, 2] / np.maximum(1, st[1:, 3]) <= 3.0))[big]
    textlike = big.sum() >= 4 and letters.mean() >= 0.7
    ink = keep[lab]
    return (255 - cv2.GaussianBlur(ink * 255, (0, 0), 1.0)).astype(np.uint8), glyph, textlike


def glyph_density(glyph, box):
    x0, y0, x1, y1 = max(0, box[0] - 10), max(0, box[1] - 10), box[2] + 10, box[3] + 10
    return float(glyph[y0:y1, x0:x1].sum() / max(1, (x1 - x0) * (y1 - y0)) * 1e4)


def load(path):
    g = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if g is None:
        return None
    s = MAX_SIDE / max(g.shape)
    if s < 1:
        g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return g


def feats(sift, ink):
    if (ink < 200).sum() < 300:
        return None, None
    kps, des = sift.detectAndCompute(ink, None)
    if des is None or len(kps) < 15:
        return None, None
    on = cv2.dilate((ink < 200).astype(np.uint8), np.ones((9, 9), np.uint8))
    keep = [i for i, k in enumerate(kps) if on[min(int(k.pt[1]), ink.shape[0] - 1), min(int(k.pt[0]), ink.shape[1] - 1)]]
    if len(keep) < 15:
        return None, None
    pts = np.float32([kps[i].pt for i in keep])
    return pts, des[keep].astype(np.float32)


def affine_ok(T):
    sx, sy = math.hypot(T[0, 0], T[1, 0]), math.hypot(T[0, 1], T[1, 1])
    if not (0.25 < sx < 4 and 0.25 < sy < 4) or np.linalg.det(T[:, :2]) <= 0:
        return None
    if abs(T[0, 1]) > 0.15 * sx or abs(T[1, 0]) > 0.15 * sy:
        return None
    return sx, sy


def verify(pa, da, pb, db, bf, min_inl, min_xspread, same_panel=False):
    m = bf.knnMatch(da, db, k=3 if same_panel else 2)
    good = []
    for ms in m:
        if same_panel:
            ms = [x for x in ms if np.hypot(*(pa[x.queryIdx] - pb[x.trainIdx])) >= SELF_GAP]
        if len(ms) >= 2 and ms[0].distance < 0.8 * ms[1].distance:
            good.append(ms[0])
    if len(good) < min_inl:
        return None
    A = np.float32([pa[g.queryIdx] for g in good])
    B = np.float32([pb[g.trainIdx] for g in good])
    T, li = cv2.estimateAffine2D(A, B, method=cv2.RANSAC, ransacReprojThreshold=3, maxIters=4000, confidence=0.999)
    if T is None:
        return None
    inl = li.ravel().astype(bool)
    n = int(inl.sum())
    if n < min_inl:
        return None
    if min(np.ptp(A[inl][:, 0]), np.ptp(B[inl][:, 0])) < min_xspread:
        return None
    s = affine_ok(T)
    if not s:
        return None
    shift = float(np.hypot(*(B[inl] - A[inl]).mean(0)))
    if same_panel and shift < SELF_GAP:
        return None
    return {'inliers': n, 'good': len(good), 'sx': round(s[0], 2), 'sy': round(s[1], 2), 'shift': round(shift),
            'box_a': [int(v) for v in np.r_[A[inl].min(0), A[inl].max(0)]], 'box_b': [int(v) for v in np.r_[B[inl].min(0), B[inl].max(0)]]}


def composite(fa, fb, ia, ib, r, out, la, lb):
    tiles = []
    for f, ink, box in ((fa, ia, r['box_a']), (fb, ib, r['box_b'])):
        img = cv2.imread(f, cv2.IMREAD_COLOR)
        s = MAX_SIDE / max(img.shape[:2])
        if s < 1:
            img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        cv2.rectangle(img, (box[0] - 5, box[1] - 5), (box[2] + 5, box[3] + 5), (0, 0, 255), 2)
        ink3 = cv2.cvtColor(ink, cv2.COLOR_GRAY2BGR)
        h = 420
        img = cv2.resize(img, (int(img.shape[1] * h / img.shape[0]), h))
        ink3 = cv2.resize(ink3, (int(ink3.shape[1] * h / ink3.shape[0]), h))
        tiles.append(np.vstack([img, np.full((8, img.shape[1], 3), 200, np.uint8), cv2.resize(ink3, (img.shape[1], h))]))
    W = sum(t.shape[1] for t in tiles) + 20
    H = max(t.shape[0] for t in tiles) + 24
    canvas = np.full((H, W, 3), 255, np.uint8)
    x = 0
    for t, lab in zip(tiles, (la, lb)):
        canvas[24:24 + t.shape[0], x:x + t.shape[1]] = t
        cv2.putText(canvas, lab[:60], (x + 4, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
        x += t.shape[1] + 20
    cv2.imwrite(out, canvas)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--min-inliers', type=int, default=20)
    ap.add_argument('--min-xspread', type=int, default=90)
    ap.add_argument('--min-votes', type=int, default=10)
    ap.add_argument('--top', type=int, default=6)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    index = json.load(open(os.path.join(a.data, 'panels', 'index.json')))
    od = os.path.join(a.data, 'plots')
    os.makedirs(os.path.join(od, 'pairs'), exist_ok=True)
    sift = cv2.SIFT_create(nfeatures=1500)
    bf = cv2.BFMatcher(cv2.NORM_L2)
    P, inks, glyphs = [], {}, {}
    pts_all, des_all, owner = [], [], []
    n_plot = 0
    for i, p in enumerate(index):
        if a.limit and i >= a.limit:
            break
        if p['w'] < 120 or p['h'] < 80:
            continue
        g = load(p['file'])
        if g is None or float((g > 235).mean()) < 0.55:
            continue
        n_plot += 1
        ink, glyph, textlike = curve_ink(g)
        if textlike:
            continue
        pts, des = feats(sift, ink)
        if pts is None:
            continue
        k = len(P)
        P.append(p)
        inks[k] = ink
        glyphs[k] = glyph
        order = np.argsort(-np.linalg.norm(des, axis=1))[:400] if len(des) > 400 else np.arange(len(des))
        pts_all.append(pts)
        des_all.append(des)
        owner.append(np.full(len(des[order]), k, np.int32))
        if i % 2000 == 0:
            print(f'  {i}/{len(index)} panels, plot-like {n_plot}, with curve ink {len(P)}', flush=True)
    if len(P) < 2:
        json.dump([], open(os.path.join(od, 'candidates.json'), 'w'))
        print('plot panels with curve ink:', len(P))
        return
    idx_des = np.vstack([d[:400] for d in des_all]).astype(np.float32)
    idx_owner = np.concatenate(owner)
    flann = cv2.FlannBasedMatcher({'algorithm': 1, 'trees': 4}, {'checks': 48})
    flann.add([idx_des])
    flann.train()
    seen, results = set(), []
    for k in range(len(P)):
        votes = {}
        m = flann.knnMatch(des_all[k], k=5)
        for ms in m:
            for x in ms:
                o = int(idx_owner[x.trainIdx])
                if o != k:
                    votes[o] = votes.get(o, 0) + 1
        cands = sorted(((v, o) for o, v in votes.items() if v >= a.min_votes), reverse=True)[:a.top]
        for v, o in cands:
            key = (min(k, o), max(k, o))
            if key in seen:
                continue
            seen.add(key)
            r = verify(pts_all[k], des_all[k], pts_all[o], des_all[o], bf, a.min_inliers, a.min_xspread)
            if not r or max(glyph_density(glyphs[k], r['box_a']), glyph_density(glyphs[o], r['box_b'])) > 1.5:
                continue   # chemical structures, legends and schemes are dense with small marks; the inside of a plot is not
            pa, pb = P[k], P[o]
            png = os.path.join(od, 'pairs', f'{len(results):05d}.png')
            composite(pa['file'], pb['file'], inks[k], inks[o], r, png, pa['id'], pb['id'])
            results.append({'a': pa['id'], 'b': pb['id'], 'inliers': r['inliers'], 'good': r['good'], 'variant': 'curve-ink', 'scale': round((r['sx'] * r['sy']) ** 0.5, 2), 'rot': 0.0,
                            'sx': r['sx'], 'sy': r['sy'], 'same_paper': pa['pmcid'] == pb['pmcid'], 'priority': 1 if pa['pmcid'] != pb['pmcid'] else 2, 'composite': png, 'box_a': r['box_a'], 'box_b': r['box_b']})
        # clone inside the panel
        r = verify(pts_all[k], des_all[k], pts_all[k], des_all[k], bf, a.min_inliers, a.min_xspread, same_panel=True)
        if r and max(glyph_density(glyphs[k], r['box_a']), glyph_density(glyphs[k], r['box_b'])) <= 1.5:
            pa = P[k]
            png = os.path.join(od, 'pairs', f'{len(results):05d}.png')
            composite(pa['file'], pa['file'], inks[k], inks[k], r, png, pa['id'], pa['id'] + ' (shifted copy)')
            results.append({'a': pa['id'], 'b': pa['id'], 'inliers': r['inliers'], 'good': r['good'], 'variant': 'curve-ink clone', 'scale': round((r['sx'] * r['sy']) ** 0.5, 2), 'rot': 0.0,
                            'sx': r['sx'], 'sy': r['sy'], 'same_paper': True, 'priority': 2, 'composite': png, 'box_a': r['box_a'], 'box_b': r['box_b']})
        if k % 500 == 0:
            print(f'  matched {k}/{len(P)}, candidates {len(results)}', flush=True)
    results.sort(key=lambda r: (r['priority'], -r['inliers']))
    json.dump(results, open(os.path.join(od, 'candidates.json'), 'w'), indent=0)
    print(f"plot-like panels {n_plot}, with curve ink {len(P)}; candidates {len(results)} (two papers {sum(1 for r in results if not r['same_paper'])}, clones {sum(1 for r in results if 'clone' in r['variant'])})")


if __name__ == '__main__':
    main()
