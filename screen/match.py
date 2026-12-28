"""Find panels that contain the same image region, across the whole corpus.

Step 1: SIFT keypoints and descriptors per panel (grey, longest side 900 px),
        plus a horizontally mirrored and a contrast-inverted variant of each panel
        on the query side, so mirrored or inverted copies are found too.
Step 2: a FLANN index over the descriptors of every panel; each panel's variants
        query it, votes are counted per candidate panel (own panel excluded),
        the top candidates with enough votes are kept.
Step 3: geometric check: Lowe-ratio matches between the pair, RANSAC homography,
        inliers counted. A pair is a candidate when inliers >= --min-inliers and
        the homography is a plausible similarity (scale 0.2 to 5, no shear).
Step 4: duplicates among candidates are merged (A-B == B-A), and each pair gets
        a side-by-side composite PNG for review.

Output: data/matches/candidates.json and data/matches/pairs/*.png
"""
import argparse, json, math, os
import cv2
import numpy as np

MAX_SIDE = 900
N_FEATURES = 1200
KEEP_DESC = 400        # strongest descriptors per panel kept in the global index


def load_gray(path):
    img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    s = MAX_SIDE / max(img.shape)
    if s < 1:
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return img


def sift_feats(sift, gray):
    kps, des = sift.detectAndCompute(gray, None)
    if des is None or len(kps) < 10:
        return None, None
    # keep the strongest responses
    order = np.argsort([-k.response for k in kps])[:KEEP_DESC]
    pts = np.float32([kps[i].pt for i in order])
    return pts, des[order].astype(np.float32)


def photo_score(gray):
    """Share of near-white pixels: plots and tables are mostly white, photographs,
    micrographs, blots, scans and flow plots are not. Below 0.55 counts as photo-like."""
    return float((gray > 235).mean())


def similarity_params(H):
    """Return (scale, rotation_deg, shear) of a homography treated as affine."""
    a, b, c, d = H[0, 0], H[0, 1], H[1, 0], H[1, 1]
    sx = math.hypot(a, c)
    sy = math.hypot(b, d)
    rot = math.degrees(math.atan2(c, a))
    shear = abs((a * b + c * d) / (sx * sy + 1e-9))
    persp = abs(H[2, 0]) + abs(H[2, 1])
    return (sx + sy) / 2, rot, shear, persp


def verify(ptsA, desA, ptsB, desB, bf):
    m = bf.knnMatch(desA, desB, k=2)
    good = [p[0] for p in m if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(good) < 10:
        return None
    src = np.float32([ptsA[g.queryIdx] for g in good]).reshape(-1, 1, 2)
    dst = np.float32([ptsB[g.trainIdx] for g in good]).reshape(-1, 1, 2)
    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    if H is None:
        return None
    inl = int(mask.sum())
    scale, rot, shear, persp = similarity_params(H)
    if not (0.2 <= scale <= 5.0) or shear > 0.35 or persp > 0.002:
        return None
    return {'inliers': inl, 'good': len(good), 'scale': round(scale, 3), 'rot': round(rot, 1), 'H': H.tolist()}


def composite(pathA, pathB, out, labelA, labelB):
    A = cv2.imread(pathA)
    B = cv2.imread(pathB)
    h = 420
    A = cv2.resize(A, (int(A.shape[1] * h / A.shape[0]), h))
    B = cv2.resize(B, (int(B.shape[1] * h / B.shape[0]), h))
    gap = np.full((h, 24, 3), 255, np.uint8)
    img = np.hstack([A, gap, B])
    canvas = np.full((h + 60, img.shape[1], 3), 255, np.uint8)
    canvas[60:, :] = img
    cv2.putText(canvas, labelA[:70], (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.putText(canvas, labelB[:70], (A.shape[1] + 30, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.putText(canvas, 'left: A   right: B', (6, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (90, 90, 90), 1, cv2.LINE_AA)
    cv2.imwrite(out, canvas)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--min-votes', type=int, default=12)
    ap.add_argument('--min-inliers', type=int, default=14)
    ap.add_argument('--top', type=int, default=8, help='candidates per query panel after voting')
    ap.add_argument('--no-variants', action='store_true')
    a = ap.parse_args()
    index = json.load(open(os.path.join(a.data, 'panels', 'index.json')))
    out_dir = os.path.join(a.data, 'matches')
    os.makedirs(os.path.join(out_dir, 'pairs'), exist_ok=True)
    sift = cv2.SIFT_create(nfeatures=N_FEATURES)
    bf = cv2.BFMatcher(cv2.NORM_L2)

    # step 1: features
    feats = {}
    grays = {}
    white = {}
    print(f'panels: {len(index)}; extracting SIFT...', flush=True)
    for i, p in enumerate(index):
        g = load_gray(p['file'])
        if g is None:
            continue
        pts, des = sift_feats(sift, g)
        if des is None:
            continue
        feats[p['id']] = (pts, des)
        grays[p['id']] = g
        white[p['id']] = photo_score(g)
        if i % 2000 == 0:
            print(f'  {i}/{len(index)}', flush=True)
    ids = list(feats)
    print(f'panels with features: {len(ids)}', flush=True)

    # step 2: global FLANN index
    flann = cv2.FlannBasedMatcher({'algorithm': 1, 'trees': 6}, {'checks': 48})
    for pid in ids:
        flann.add([feats[pid][1]])
    flann.train()
    print('index trained; voting...', flush=True)

    variants = [('orig', lambda g: g)]
    if not a.no_variants:
        variants += [('mirror', lambda g: cv2.flip(g, 1)), ('invert', lambda g: 255 - g)]
    cand_pairs = {}
    for qi, pid in enumerate(ids):
        g = grays[pid]
        for vname, fn in variants:
            if vname == 'orig':
                pts, des = feats[pid]
            else:
                pts, des = sift_feats(sift, fn(g))
                if des is None:
                    continue
            matches = flann.knnMatch(des, k=4)
            votes = {}
            for ms in matches:
                for m in ms:
                    if m.imgIdx == qi:
                        continue
                    votes[m.imgIdx] = votes.get(m.imgIdx, 0) + 1
            top = sorted(votes.items(), key=lambda kv: -kv[1])[:a.top]
            for ti, v in top:
                if v < a.min_votes:
                    continue
                key = tuple(sorted((pid, ids[ti])))
                prev = cand_pairs.get(key)
                if prev is None or v > prev[0]:
                    cand_pairs[key] = (v, vname, pid)
        if qi % 1000 == 0:
            print(f'  voted {qi}/{len(ids)}; candidate pairs so far {len(cand_pairs)}', flush=True)
    print(f'candidate pairs after voting: {len(cand_pairs)}; verifying...', flush=True)

    # step 3: geometric verification
    by_id = {p['id']: p for p in index}
    results = []
    for n, ((idA, idB), (votes, vname, qpid)) in enumerate(cand_pairs.items()):
        gA = grays[idA]
        if vname == 'mirror':
            gA = cv2.flip(gA, 1)
        elif vname == 'invert':
            gA = 255 - gA
        ptsA, desA = feats[idA] if vname == 'orig' else sift_feats(sift, gA)
        if desA is None:
            continue
        ptsB, desB = feats[idB]
        r = verify(ptsA, desA, ptsB, desB, bf)
        if r is None or r['inliers'] < a.min_inliers:
            continue
        pA, pB = by_id[idA], by_id[idB]
        same_paper = pA['pmcid'] == pB['pmcid']
        same_fig = same_paper and pA['href'] == pB['href']
        out_png = os.path.join(out_dir, 'pairs', f'{len(results):05d}.png')
        composite(pA['file'], pB['file'], out_png, f"A {idA}", f"B {idB}")
        photo_a, photo_b = white[idA] < 0.55, white[idB] < 0.55
        priority = 1 if (photo_a and photo_b) else (2 if (photo_a or photo_b) else 3)
        results.append({'a': idA, 'b': idB, 'votes': votes, 'variant': vname, **{k: v for k, v in r.items() if k != 'H'},
                        'same_paper': same_paper, 'same_figure': same_fig, 'white_a': round(white[idA], 3), 'white_b': round(white[idB], 3),
                        'priority': priority, 'composite': out_png})
        if n % 500 == 0:
            print(f'  verified {n}/{len(cand_pairs)}; kept {len(results)}', flush=True)
    results.sort(key=lambda r: (r['priority'], -r['inliers']))
    json.dump(results, open(os.path.join(out_dir, 'candidates.json'), 'w'), indent=0)
    sp = sum(1 for r in results if r['same_paper'])
    pr = {k: sum(1 for r in results if r['priority'] == k) for k in (1, 2, 3)}
    print(f'verified pairs: {len(results)} (same paper {sp}, across papers {len(results) - sp}, mirrored {sum(1 for r in results if r["variant"] == "mirror")}, inverted {sum(1 for r in results if r["variant"] == "invert")}); '
          f'priority 1 (both photo-like) {pr[1]}, priority 2 {pr[2]}, priority 3 (both plot-like) {pr[3]}')


if __name__ == '__main__':
    main()
