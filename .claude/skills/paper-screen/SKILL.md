---
name: paper-screen
description: Run the integrity screen over clinical trial publications the user can access (image reuse, survival curves, recomputed statistics, abstract vs registry), read the flagged items yourself, and bundle findings that contain no PDF and no image. Use when the user says /paper-screen, asks to screen papers, check figures, or help with the TrialsAlert melanoma screen.
---

# Paper screen

You are running an integrity screen over clinical trial publications on the user's own machine. The user has
(or can get) PDFs of papers that are behind a paywall for everyone else, through a university or hospital
login. The PDFs stay here. What leaves is `out/findings.json` and `out/REPORT.md`: PMIDs, numbers and verdicts.

Wording rule, everywhere, in every file and every message: "the same image under different labels",
"the p printed does not follow from the interval", "the abstract and the registry disagree". Never "fraud",
"manipulation", "fabricated" or "misconduct". Nothing here is a finding until a person has compared the originals.

## 0. Setup (once)

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

## 1. Get the papers into `inbox/`

The target list is `targets/melanoma_wall_list.csv` (1,346 melanoma trial papers with no open copy; the
`priority` column puts the 143 result papers first; `targets/melanoma_wall_results.csv` is those 143 alone).
Each row has a PMID, the journal, the year and the trial numbers.

Ask the user how they reach papers:

- **By hand.** They download each PDF through their library and save it as `inbox/PMID<number>.pdf`. Give them
  the list in batches of 20 as `https://pubmed.ncbi.nlm.nih.gov/<pmid>/` links (the "Full text links" box on
  PubMed goes to the publisher; their library proxy takes it from there). Any file name works if the PDF
  prints its DOI on the first pages; otherwise the PMID name is required.
- **With a browser you control** (Claude in Chrome, the built-in browser, computer use, if the user has one of
  them connected and agrees). Open the PubMed page of each PMID, follow the full-text link through the user's
  library proxy, let the user log in themselves (never type or store their credentials), save the PDF into
  `inbox/` as `PMID<number>.pdf`. Go one paper at a time, with a pause between papers, and stop if the
  publisher shows a rate-limit or terms page: these are reader copies under the user's own licence, never a bulk
  download.

Only papers the user is entitled to read. Do not fetch from shadow libraries, do not accept PDFs the user did
not obtain under their own access, and never copy a PDF out of this folder.

## 2. Run the checks

```
./run.sh targets/melanoma_wall_list.csv
```

It is resumable: run it again after adding PDFs. Steps, each a script in `screen/`:
ingest (PMID, PubMed record, images and captions out of the PDF) → pdf_text_checks (statcheck, ratio/CI/p,
k of n, paper-mill and chatbot phrases, text shared between papers) → registry_slice_api + registry_vs_paper
(ClinicalTrials.gov record vs the abstract: enrollment, primary endpoint, hazard ratio) → panels → match
(SIFT + RANSAC, mirrored and inverted variants) → clone_scan (copy-move inside a panel) → vector_km (survival
curves read from the PDF's vector paths: duplicated step patterns, more drops than patients at risk, curve
median vs text median) → plot_ink → blot_checks → review_queue → report.

A batch of 20 papers takes a few minutes on a laptop. If a step fails, read its log in `logs/`, fix or skip,
and continue with the next script by hand with `.venv/bin/python -I screen/<script>.py --data data`.

## 3. Read the review queue yourself

`data/review/queue.json` lists every candidate that needs eyes, with a composite image and the exact question.
For each item, in order:

1. `python screen/review_record.py --data data --show N` prints the question and the composite path.
2. Read the composite image with your image-reading tool and answer the question in the JSON shape it asks for.
   Give the innocent explanation first; most matches are a declared raw-versus-annotated pair, a shared control
   arm, a zoom of the same field, or two crops of one figure. Be strict: same axes with different points is "no".
3. `python screen/review_record.py --data data --n N --verdict '<json>'`

Read every item of priority 1 and 2. If the queue is long (over 150), tell the user the count and ask whether to
go on or to cap it with `--max-items`. Do not skip the clones, km and blots items: they are few.

## 4. Report and bundle

```
.venv/bin/python -I screen/report.py --data data
.venv/bin/python -I screen/bundle.py --data data --target targets/melanoma_wall_list.csv
```

Then tell the user, in plain words: how many papers went through, how many items you read, what you called
"yes" or "partial" and why, and the registry disagreements. Point them to `out/REPORT.md`. Check that
`out/findings.json` names no local path and holds no image before they send it.

The findings go back to the screen's maintainer as a GitHub issue on this repository with `out/findings.json`
attached, or by direct message on X to @iamtheobserver1. The PDFs never go anywhere.

## If asked what this is

Part of TrialsAlert's registry-to-paper screen: every paper cited by a registered trial of one condition is
checked against the trial's registry record and against itself. The open-access half runs on the maintainer's
machine; this skill lets anyone with legitimate access run the same checks on the paywalled half, so the
screen covers the papers that report the results, not only the ones that happened to be free.
