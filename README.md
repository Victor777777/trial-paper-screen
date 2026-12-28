# trial-paper-screen

An integrity screen for the papers that report clinical trial results, packaged as a Claude Code skill so that
anyone with a university or hospital login can run it on papers the rest of us cannot reach.

It checks a PDF against itself (images, survival curves, statistics, text) and against the trial's record on
ClinicalTrials.gov (patients, primary endpoint, hazard ratio). The PDFs never leave your machine. What comes out
is one JSON file and one Markdown report with PMIDs, numbers and verdicts.

## Why this exists

[TrialsAlert](https://trialsalert.com) keeps a copy of every trial in the ClinicalTrials.gov registry and the
papers each trial cites. In December 2026 we ran the screen over melanoma: 3,486 papers cited by registered
melanoma trials. The 1,001 open-access ones went through on our own machine.

1,346 papers have no free copy anywhere. 143 of them are the papers that report a trial's results: J Clin
Oncol, Lancet Oncol, Clin Cancer Res, NEJM. The paywall sits on exactly the papers that need checking most.
The only check we can run on those is the abstract against the registry.

We will not take PDFs from shadow libraries and we will not host anyone's PDFs. So instead of asking people to
send us papers, we packaged the screen so they can run it themselves, on their own machine, on papers they are
entitled to read, and send back only the findings.

## What it checks

| Check | Method | Script |
|---|---|---|
| The same image under different labels | panels cut along figure gutters; SIFT keypoints with mirrored and contrast-inverted variants; FLANN voting over the batch; RANSAC similarity check; a side-by-side composite per pair | `panels.py`, `match.py` |
| A region repeated inside one panel | self-matching of SIFT descriptors, clusters of equal displacement | `clone_scan.py` |
| Survival curves | the Kaplan-Meier steps read from the PDF's vector drawing: the same step pattern in two places, more drops than patients at risk, the curve's median vs the median stated in the text | `vector_km.py` |
| Repeated curve ink in raster plots | axes and text stripped, SIFT on the remaining ink, affine check | `plot_ink.py` |
| Gels and blots | splice lines by background jumps, bands that match pixel for pixel | `blot_checks.py` |
| Reported p vs the test statistic | statcheck, Handmer's port of Nuijten et al. | `ext/handmer/statcheck.py` |
| Ratio, confidence interval and p that disagree | estimate inside its CI, CI symmetric on the log scale, p implied by the CI vs the p printed, one-sided handling | `stats_checks.py` |
| "k of n (p%)" arithmetic, paper-mill phrases, chatbot residue, hidden reviewer prompts, text shared between two papers | regexes and 8-word shingles | `pdf_text_checks.py` |
| Abstract vs registry | patients in the abstract vs actual enrollment; primary endpoint vs registered primary outcomes; hazard ratio vs posted analyses | `registry_slice_api.py`, `registry_vs_paper.py` |

Carlisle's baseline-balance test and the repeated-table-run check need table structure that a PDF does not give,
so they are left out here; they run on the open-access half through PMC's XML.

Everything the matchers flag goes into a review queue. Claude Code reads each composite and answers a fixed
question in JSON, innocent explanation first. Most matches are a declared raw-versus-annotated pair, a shared
control arm redrawn in two figures, a zoom of the same field, or two crops of one figure. The verdict file says
so, and the report says so.

## How it was built

The checks come from the screen running on a Mac mini for the melanoma corpus (code in the TrialsAlert lab,
written with Claude Code over two days in December 2026). The CPU image matching, the vector reading of survival
curves and the registry comparison are ours. The statcheck, Carlisle, text-pattern and seeded-RNG modules are
copied from Casey Handmer's [figure-screen](https://github.com/CHandmer/figure-screen) (MIT, see
`screen/ext/handmer/NOTICE.md`); his repo describes the method and runs the image parts on CUDA, which is why
ours are OpenCV ports.

For this package, the model judge (which on our side goes through a ChatGPT subscription) was replaced by a
review queue that Claude Code reads with its own eyes, the PMC inputs were replaced by PDF-only paths, and the
registry comes from the public ClinicalTrials.gov API instead of our local copy. The skill file
`.claude/skills/paper-screen/SKILL.md` is the whole operating procedure.

## Run it

You need Python 3.11 or later, [Claude Code](https://claude.com/claude-code), and for the automatic fetch either
the Claude in Chrome extension or computer use in the Claude desktop app (so Claude can work in your browser,
with your library session).

```
git clone https://github.com/Victor777777/trial-paper-screen
cd trial-paper-screen
./install.sh
claude
```

Then type `/paper-screen`. Claude Code will:

1. **Fetch the papers through your own access.** It builds a plan from the target list
   (`targets/melanoma_wall_list.csv`, 1,346 papers; the 143 result papers first), asks you for your library's
   proxy prefix, then opens each paper in your browser, one at a time, clicks the PDF, waits about 30 seconds,
   and files the download as `inbox/PMID<number>.pdf` (`screen/fetch_plan.py`, `screen/fetch_collect.py`).
   When a login page appears it stops and asks you to log in; it never sees or stores your credentials. A paywall
   is marked "no access" and skipped; a CAPTCHA or rate-limit page stops the loop for ten minutes. The 143
   result papers take about an hour and a half of browser time, and you can walk away. Without a browser tool it
   gives you the links in batches of 20 and sorts whatever you download.
2. Run `./run.sh`: ingest, text and stats, registry, panels, image pairs, copy-move, survival curves, curve ink,
   blots, review queue, report. A batch of 20 papers takes a few minutes on a laptop.
3. Read the review queue itself and record a verdict per item.
4. Write `out/findings.json` and `out/REPORT.md`, and tell you what it found.

Without Claude Code the scripts run on their own: `./run.sh`, then read `data/review/queue.json` and record your
own verdicts with `screen/review_record.py`, then `screen/report.py` and `screen/bundle.py`.

## What leaves your machine

`out/findings.json` and `out/REPORT.md`. They hold PMIDs, trial numbers, the numbers read from the papers, short
quoted contexts, and the verdicts. They hold no PDF, no image, no composite and no path into your folders
(`bundle.py` strips them). `data/`, `inbox/`, `logs/` and `out/` are in `.gitignore` so nothing is committed by
accident.

Send the two files back as an issue on this repository, or by direct message to
[@iamtheobserver1](https://x.com/iamtheobserver1) on X. We merge them with the open-access half of the melanoma
screen, read every flagged item against the originals, and publish what holds, with the registry record linked.

## Rules

- Only papers you can read under your own access. No shadow libraries. Reader copies, one at a time, at a
  human pace: the fetch loop opens one paper, waits, opens the next. It is a reader with a licence, not a crawler.
- Wording, in every file and every message: "the same image under different labels", "the p printed does not
  follow from the interval", "the abstract and the registry disagree". Never "fraud", "manipulation" or
  "misconduct". An automated matcher and one model read are not a finding. A person comparing the originals is.
- Other conditions: build your own target list (one PMID a row, with `ref_type` and `trials` columns if you
  have them) and pass it to `./run.sh`. The registry lookup works for any NCT number.

MIT licence. Questions and findings: open an issue.
