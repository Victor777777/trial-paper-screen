"""Attach a prompt to every blot candidate (seams and duplicated bands) so judge.py --mode generic can read them."""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SEAM = """This is a gel or western blot panel from a published figure. A red vertical line marks a column where an automated check found an abrupt change in the background (level jump {jump} grey levels, noise ratio {nr}, a vertical edge through {es:.0%} of the background rows).
Paper {p} ({y}), {label}. Caption excerpt: {cap}
Answer in JSON only with keys:
"splice_line": "yes" | "unclear" | "no"  (yes = the background on the two sides of the line differs in level, grain or texture as two separately cut strips joined together would; no = a lane border, a drawn divider, a well edge, a panel edge or an exposure gradient)
"declared": "yes" | "no" | "unclear"  (does the caption or a drawn gap/black line declare the splice?)
"confidence": 0 to 1
"innocent_explanation": one sentence or "none apparent"
"note": one short sentence for a human reviewer"""

BAND = """Gel or western blot panel(s) from one published paper. The red box and the blue box mark two bands whose pixels match after resizing (normalised cross-correlation {ncc}, variant {var}). Genuine bands of one protein look alike, but their grain and edge detail do not repeat exactly.
Paper {p} ({y}), {label}. Caption excerpt: {cap}
Answer in JSON only with keys:
"same_band": "yes" | "unclear" | "no"  (yes = the two boxed bands are the same image of a band, copied; no = similar bands with different grain, edge or background detail)
"confidence": 0 to 1
"what_matches": one sentence
"innocent_explanation": one sentence (same loading control shown twice and declared, a repeated reference lane, compression) or "none apparent"
"note": one short sentence for a human reviewer"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    a = ap.parse_args()
    import judge
    metas = judge.load_metas(a.data)
    path = os.path.join(a.data, 'blots', 'candidates.json')
    cands = json.load(open(path))
    for c in cands:
        if c['kind'] == 'seam':
            p, y, label, cap = judge.fig_info(metas, c['panel'])
            c['prompt'] = SEAM.format(jump=c['jump'], nr=c['noise_ratio'], es=c['edge_share'], p=p, y=y, label=label, cap=cap)
            c['answer_key'] = 'splice_line'
        else:
            p, y, label, cap = judge.fig_info(metas, c['panel_a'])
            c['prompt'] = BAND.format(ncc=c['ncc'], var=c['variant'], p=p, y=y, label=label, cap=cap)
            c['answer_key'] = 'same_band'
    json.dump(cands, open(path, 'w'), indent=0)
    print('prompts attached to', len(cands), 'blot candidates')


if __name__ == '__main__':
    main()
