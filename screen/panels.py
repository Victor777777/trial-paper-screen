"""Split downloaded figures into panels.

Method: the figure background colour is the median of its border pixels. Rows and
columns where almost every pixel matches that background are gutters; the figure
is cut along gutters recursively (horizontal then vertical) until no gutter is
left or a cell is too small. Cells that are nearly blank are dropped.

Writes data/panels/{PMCID}/{href}_p{n}.png and data/panels/index.json:
  [{id, pmcid, href, fig_label, n, bbox:[x,y,w,h], file, w, h}]
"""
import argparse, glob, json, os
import cv2
import numpy as np

MIN_SIDE = 80          # px, smallest panel kept
GUTTER_FRAC = 0.985    # share of background pixels for a row/col to be a gutter
BG_TOL = 18            # grey-level tolerance around the background colour
MIN_GUTTER = 4         # px, minimum gutter thickness


def background(gray):
    border = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
    return int(np.median(border))


def gutters(mask_1d, min_run):
    """Return (start, end) runs of True of length >= min_run."""
    runs, start = [], None
    for i, v in enumerate(mask_1d):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start >= min_run:
                runs.append((start, i))
            start = None
    if start is not None and len(mask_1d) - start >= min_run:
        runs.append((start, len(mask_1d)))
    return runs


def split(gray, bg, x0, y0, depth=0):
    h, w = gray.shape
    if h < MIN_SIDE or w < MIN_SIDE:
        return []
    isbg = np.abs(gray.astype(np.int16) - bg) <= BG_TOL
    for axis in (0, 1):  # 0: cut along rows (horizontal gutters), 1: along columns
        frac = isbg.mean(axis=1 - axis)
        runs = gutters(frac >= GUTTER_FRAC, MIN_GUTTER)
        # ignore gutters touching the edges (margins)
        inner = [(a, b) for a, b in runs if a > 0 and b < len(frac)]
        if not inner or depth > 6:
            continue
        cuts = [0] + [((a + b) // 2) for a, b in inner] + [len(frac)]
        parts = []
        for a, b in zip(cuts[:-1], cuts[1:]):
            if b - a < MIN_SIDE:
                continue
            sub = gray[a:b, :] if axis == 0 else gray[:, a:b]
            sx, sy = (x0, y0 + a) if axis == 0 else (x0 + a, y0)
            parts.extend(split(sub, bg, sx, sy, depth + 1))
        if len(parts) >= 2:
            return parts
    # no useful gutter: trim margins and return the cell
    isbg_rows = isbg.mean(axis=1) >= GUTTER_FRAC
    isbg_cols = isbg.mean(axis=0) >= GUTTER_FRAC
    ys = np.where(~isbg_rows)[0]
    xs = np.where(~isbg_cols)[0]
    if len(ys) == 0 or len(xs) == 0:
        return []
    y1, y2, x1, x2 = ys[0], ys[-1] + 1, xs[0], xs[-1] + 1
    if y2 - y1 < MIN_SIDE or x2 - x1 < MIN_SIDE:
        return []
    cell = gray[y1:y2, x1:x2]
    if cell.std() < 8:  # blank or flat
        return []
    return [(x0 + x1, y0 + y1, x2 - x1, y2 - y1)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--max-side', type=int, default=2200, help='downscale very large figures before splitting')
    a = ap.parse_args()
    out_dir = os.path.join(a.data, 'panels')
    os.makedirs(out_dir, exist_ok=True)
    index = []
    metas = sorted(glob.glob(os.path.join(a.data, 'meta', '*.json')))
    nfig = 0
    for mp in metas:
        m = json.load(open(mp))
        pmcid = m['pmcid']
        for fig in m.get('figs', []):
            if not fig.get('file') or not os.path.exists(fig['file']):
                continue
            img = cv2.imread(fig['file'], cv2.IMREAD_COLOR)
            if img is None:
                continue
            nfig += 1
            scale = 1.0
            if max(img.shape[:2]) > a.max_side:
                scale = a.max_side / max(img.shape[:2])
                img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            bg = background(gray)
            boxes = split(gray, bg, 0, 0)
            if not boxes:
                boxes = [(0, 0, gray.shape[1], gray.shape[0])]
            pdir = os.path.join(out_dir, pmcid)
            os.makedirs(pdir, exist_ok=True)
            for n, (x, y, w, h) in enumerate(boxes):
                crop = img[y:y + h, x:x + w]
                fn = os.path.join(pdir, f"{fig['href']}_p{n}.png")
                cv2.imwrite(fn, crop)
                index.append({'id': f"{pmcid}/{fig['href']}_p{n}", 'pmcid': pmcid, 'href': fig['href'], 'fig_label': fig.get('label'), 'n': n,
                              'bbox': [int(x / scale), int(y / scale), int(w / scale), int(h / scale)], 'file': fn, 'w': int(w), 'h': int(h)})
    json.dump(index, open(os.path.join(out_dir, 'index.json'), 'w'))
    print(f'figures {nfig} -> panels {len(index)} (index at {out_dir}/index.json)')


if __name__ == '__main__':
    main()
