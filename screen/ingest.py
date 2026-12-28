"""Take the PDFs in the inbox and prepare them for the checks.

For every PDF in --inbox:
  1. find its PMID: file named PMID12345678.pdf or 12345678.pdf, else a DOI printed on the first pages,
     resolved through PubMed (a PDF with neither is skipped and listed at the end)
  2. copy it to data/pdf/PMID<pmid>.pdf (the survival-curve and text checks read it there)
  3. extract the embedded raster images (min 250 px a side) to data/figs/PMID<pmid>/ with the nearest
     "Figure" caption on the page, and write data/meta/PMID<pmid>.json
  4. fetch the PubMed record (title, abstract, journal, year, DOI, trial numbers) into
     data/abstracts/abstracts.json and run the abstract-level checks (k of n vs %, ratio / CI / p)

Optional --targets CSV (columns pmid, ref_type, trials, ...) gives the reference type and trial numbers
the screen's own list knows; PubMed's DataBank numbers are added to them.
Nothing is downloaded from a publisher: the PDFs are the ones you put in the inbox yourself.
"""
import argparse, csv, json, os, re, shutil, sys

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pubmed, stats_checks, text_checks  # noqa: E402

MIN_SIDE = 250
DOI = re.compile(r'\b10\.\d{4,9}/[^\s"<>]+')
NCT = re.compile(r'NCT\d{8}')


def captions_on_page(page):
    caps = []
    for b in page.get_text('blocks'):
        t = re.sub(r'\s+', ' ', b[4]).strip()
        if re.match(r'^(Fig\.?|Figure|FIGURE|Supplementary Fig)', t) and len(t) > 15:
            caps.append(t[:1500])
    return caps


def extract(doc, fig_dir):
    figs = []
    for pno in range(len(doc)):
        page = doc[pno]
        caps = captions_on_page(page)
        seen = set()
        for n, img in enumerate(page.get_images(full=True)):
            xref = img[0]
            if xref in seen:
                continue
            seen.add(xref)
            try:
                pix = pymupdf.Pixmap(doc, xref)
                if pix.n - pix.alpha >= 4:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            except Exception:
                continue
            if pix.width < MIN_SIDE or pix.height < MIN_SIDE:
                continue
            href = f'p{pno + 1}_i{n}'
            path = os.path.join(fig_dir, href + '.png')
            try:
                pix.save(path)
            except Exception:
                continue
            figs.append({'id': href, 'label': f'page {pno + 1} image {n}', 'caption': ' | '.join(caps)[:3000], 'href': href, 'file': path})
    return figs


def pmid_from_name(fn):
    m = re.match(r'^(?:PMID)?(\d{6,9})\.pdf$', fn, re.I)
    return m.group(1) if m else None


def doi_in_pdf(doc):
    for pno in range(min(3, len(doc))):
        t = doc[pno].get_text()
        m = DOI.search(t)
        if m:
            return m.group(0).rstrip('.,;)')
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--inbox', required=True)
    ap.add_argument('--data', required=True)
    ap.add_argument('--targets', default='', help='CSV with pmid, ref_type, trials columns (optional)')
    a = ap.parse_args()
    D = a.data
    for d in ('pdf', 'figs', 'meta', 'abstracts'):
        os.makedirs(os.path.join(D, d), exist_ok=True)
    targets = {}
    if a.targets and os.path.exists(a.targets):
        for r in csv.DictReader(open(a.targets)):
            targets[r['pmid']] = r
    files = sorted(f for f in os.listdir(a.inbox) if f.lower().endswith('.pdf'))
    found, skipped = {}, []
    for fn in files:
        path = os.path.join(a.inbox, fn)
        pmid = pmid_from_name(fn)
        try:
            doc = pymupdf.open(path)
        except Exception as e:
            skipped.append((fn, f'cannot open: {e.__class__.__name__}'))
            continue
        if not pmid:
            doi = doi_in_pdf(doc)
            pmid = pubmed.pmid_for_doi(doi) if doi else None
            if not pmid:
                skipped.append((fn, f'no PMID in the name and no resolvable DOI ({doi or "none found"}); rename it PMID<number>.pdf'))
                doc.close()
                continue
        found[pmid] = (fn, path, doc)
    print(f'inbox: {len(files)} pdfs, {len(found)} with a PMID, {len(skipped)} skipped', flush=True)
    apath = os.path.join(D, 'abstracts', 'abstracts.json')
    abst = json.load(open(apath)) if os.path.exists(apath) else {}
    todo = [p for p in found if p not in abst]
    if todo:
        abst.update(pubmed.fetch(todo))
        json.dump(abst, open(apath, 'w'))
    n_new = n_fig = 0
    for pmid, (fn, path, doc) in found.items():
        key = f'PMID{pmid}'
        mpath = os.path.join(D, 'meta', key + '.json')
        rec = abst.get(pmid, {})
        tg = targets.get(pmid, {})
        ncts = sorted(set(rec.get('ncts', [])) | set(NCT.findall(tg.get('trials', ''))))
        ref_types = [x for x in (tg.get('ref_type') or 'RESULT').split('/') if x]
        dst = os.path.join(D, 'pdf', key + '.pdf')
        if not os.path.exists(dst):
            shutil.copyfile(path, dst)
        if os.path.exists(mpath):
            doc.close()
            continue
        fig_dir = os.path.join(D, 'figs', key)
        os.makedirs(fig_dir, exist_ok=True)
        try:
            figs = extract(doc, fig_dir)
            err = None
        except Exception as e:
            figs, err = [], f'extract: {e.__class__.__name__}'
        doc.close()
        m = {'pmcid': key, 'pmid': pmid, 'ncts': ncts, 'ref_types': ref_types, 'year': rec.get('year') or tg.get('year'), 'journal': rec.get('journal') or tg.get('journal'),
             'title': rec.get('title', ''), 'authors': rec.get('authors', []), 'doi': rec.get('doi'), 'license': 'reader copy, not redistributed', 'pdf_source': 'inbox',
             'pdf_url': f'https://pubmed.ncbi.nlm.nih.gov/{pmid}/', 'inbox_file': fn, 'figs': figs}
        if err:
            m['error'] = err
        json.dump(m, open(mpath, 'w'))
        n_new += 1
        n_fig += len(figs)
        print(f'  {key} {rec.get("journal") or ""} {rec.get("year") or ""}: {len(figs)} images, trials {" ".join(ncts) or "none"}', flush=True)
    # abstract-level checks for every paper in the inbox
    F = {'arithmetic': [], 'hr_ci_p': [], 'counts': {'pmids': len(found), 'abstracts': sum(1 for p in found if p in abst), 'with_text': 0}}
    for pmid in found:
        v = abst.get(pmid) or {}
        t = v.get('abstract') or ''
        if len(t) < 100:
            continue
        F['counts']['with_text'] += 1
        for r in text_checks.arithmetic(t):
            F['arithmetic'].append({**r, 'pmid': pmid, 'pmcid': f'PMID{pmid}'})
        for r in stats_checks.hr_ci_p(t):
            F['hr_ci_p'].append({**r, 'pmid': pmid, 'pmcid': f'PMID{pmid}'})
    json.dump(F, open(os.path.join(D, 'abstracts', 'findings.json'), 'w'), indent=0, default=float)
    for fn, why in skipped:
        print(f'  skipped {fn}: {why}')
    print(f'ingested {n_new} new papers ({n_fig} images); abstract checks: arithmetic {len(F["arithmetic"])}, ratio/CI/p {len(F["hr_ci_p"])}')


if __name__ == '__main__':
    main()
