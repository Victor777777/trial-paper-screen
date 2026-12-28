"""Copy-move check inside single panels: the same region pasted twice in one image.

For every photo-like panel (near-white share < 0.55, both sides >= 150 px): SIFT keypoints,
each descriptor matched against the others of the same image (self match excluded, Lowe
ratio against the next neighbour). Matched pairs whose displacement is larger than
--min-offset px are grouped by displacement (8 px bins); a group of --min-cluster or
more pairs is a candidate (a region repeated by translation). A mirrored variant catches
flipped copies. Each candidate gets a composite with both regions boxed.

Output: data/clones/candidates.json and data/clones/*.png
"""
import argparse, json, os
import cv2
import numpy as np

MAX_SIDE = 1000


def load(path):
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        return None, None
    s = MAX_SIDE / max(img.shape[:2])
    if s < 1:
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return img, cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def clusters(pairs, min_offset, min_cluster):
    """pairs: list of (xa, ya, xb, yb). Group by displacement bin, return groups."""
    bins = {}
    for xa, ya, xb, yb in pairs:
        dx, dy = xb - xa, yb - ya
        if dx * dx + dy * dy < min_offset * min_offset:
            continue
        # canonical direction so (a->b) and (b->a) land in one bin
        if dx < 0 or (dx == 0 and dy < 0):
            dx, dy, xa, ya, xb, yb = -dx, -dy, xb, yb, xa, ya
        key = (int(round(dx / 8)), int(round(dy / 8)))
        bins.setdefault(key, []).append((xa, ya, xb, yb))
    out = []
    for key, v in bins.items():
        if len(v) >= min_cluster:
            a = np.array([(p[0], p[1]) for p in v])
            b = np.array([(p[2], p[3]) for p in v])
            # the duplicated region should have some extent, not a single speck matched many times
            ext = max(np.ptp(a[:, 0]), np.ptp(a[:, 1]))
            if ext < 20:
                continue
            out.append({'n': len(v), 'offset': [int(key[0] * 8), int(key[1] * 8)],
                        'box_a': [int(a[:, 0].min()), int(a[:, 1].min()), int(a[:, 0].max()), int(a[:, 1].max())],
                        'box_b': [int(b[:, 0].min()), int(b[:, 1].min()), int(b[:, 0].max()), int(b[:, 1].max())]})
    out.sort(key=lambda c: -c['n'])
    return out


def self_matches(sift, bf, gray, gray2=None):
    kps, des = sift.detectAndCompute(gray, None)
    if des is None or len(kps) < 20:
        return []
    if gray2 is None:
        m = bf.knnMatch(des, des, k=4)
        pairs = []
        for ms in m:
            cands = [x for x in ms if x.trainIdx != x.queryIdx]
            if len(cands) < 2:
                continue
            if cands[0].distance < 0.6 * cands[1].distance and cands[0].distance < 180:
                pa, pb = kps[cands[0].queryIdx].pt, kps[cands[0].trainIdx].pt
                pairs.append((pa[0], pa[1], pb[0], pb[1]))
        return pairs
    kps2, des2 = sift.detectAndCompute(gray2, None)
    if des2 is None or len(kps2) < 20:
        return []
    m = bf.knnMatch(des, des2, k=2)
    w = gray.shape[1]
    pairs = []
    for ms in m:
        if len(ms) == 2 and ms[0].distance < 0.6 * ms[1].distance and ms[0].distance < 180:
            pa, pb = kps[ms[0].queryIdx].pt, kps2[ms[0].trainIdx].pt
            xb = w - 1 - pb[0]  # map mirrored coordinates back
            if abs(xb - pa[0]) < 3 and abs(pb[1] - pa[1]) < 3:
                continue  # a point matching its own mirror image on the symmetry axis
            pairs.append((pa[0], pa[1], xb, pb[1]))
    return pairs


def composite(img, c, out):
    vis = img.copy()
    for box, col in ((c['box_a'], (0, 0, 255)), (c['box_b'], (255, 0, 0))):
        cv2.rectangle(vis, (box[0] - 6, box[1] - 6), (box[2] + 6, box[3] + 6), col, 2)
    cv2.imwrite(out, vis)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--min-offset', type=int, default=30)
    ap.add_argument('--min-cluster', type=int, default=12)
    a = ap.parse_args()
    index = json.load(open(os.path.join(a.data, 'panels', 'index.json')))
    out_dir = os.path.join(a.data, 'clones')
    os.makedirs(out_dir, exist_ok=True)
    sift = cv2.SIFT_create(nfeatures=2500)
    bf = cv2.BFMatcher(cv2.NORM_L2)
    results = []
    checked = 0
    for i, p in enumerate(index):
        if p['w'] < 150 or p['h'] < 150:
            continue
        img, gray = load(p['file'])
        if gray is None or float((gray > 235).mean()) >= 0.55:
            continue
        checked += 1
        for variant, g2 in (('translate', None), ('mirror', cv2.flip(gray, 1))):
            pairs = self_matches(sift, bf, gray, g2)
            for c in clusters(pairs, a.min_offset, a.min_cluster)[:2]:
                out_png = os.path.join(out_dir, f"{len(results):05d}.png")
                composite(img, c, out_png)
                results.append({'panel': p['id'], 'pmcid': p['pmcid'], 'href': p['href'], 'variant': variant, **c, 'composite': out_png, 'file': p['file']})
        if i % 1000 == 0:
            print(f'  {i}/{len(index)} panels, checked {checked}, candidates {len(results)}', flush=True)
    results.sort(key=lambda r: -r['n'])
    json.dump(results, open(os.path.join(out_dir, 'candidates.json'), 'w'), indent=0)
    print(f'photo-like panels checked {checked}; copy-move candidates {len(results)} (mirror {sum(1 for r in results if r["variant"] == "mirror")})')


if __name__ == '__main__':
    main()
