# trial-paper-screen

A Claude Code skill that fetches a list of paywalled papers through your own library access, in your own
browser, one every 30 seconds, into a folder you can hand to the researcher who asked for them. It also ships
the integrity screen those papers are wanted for, in case you prefer to run it yourself and send only findings.

## Why this exists

Everyone is scanning papers right now: image reuse, recomputed statistics, registry checks. Most of the papers
that matter are behind paywalls. Only people with a university or hospital login can open them, and when one of
them offers to help, they do it by hand: one paper, one click, one download, thirty seconds, hundreds of times.
Nobody finishes.

[TrialsAlert](https://trialsalert.com) keeps a copy of every trial in the ClinicalTrials.gov registry and the
papers each trial cites. In December 2026 we screened melanoma: 3,486 papers cited by registered melanoma
trials. The 1,001 open-access ones went through. 1,346 have no free copy anywhere, and 143 of them are the
papers that report a trial's results (J Clin Oncol, Lancet Oncol, Clin Cancer Res, NEJM). The paywall sits on
exactly the papers that need checking most.

This skill is the fetch, automated, for anyone with access. The list it ships with is ours; it takes any list.

A third list, `targets/melanoma_open_no_login.csv`, holds 118 of those papers that Semantic Scholar reports as free
to read on the publisher's site but that refuse scripts (403 or an HTML page instead of the PDF). They need no
login, only a browser: anyone can run the loop on that list.

## What it does

1. You clone the repo, run `./install.sh`, open Claude Code in the folder and type `/paper-screen`.
2. Claude Code checks which tool it has to work in your browser: the Claude in Chrome extension (your real
   Chrome, your library session), or computer use in the Claude desktop app. Without either, it gives you links
   in batches of 20 and sorts what you download.
3. It asks for your library's proxy prefix (the one in the address bar when you open an article through the
   library) and builds the plan: PMID, DOI, publisher page, proxied page (`screen/fetch_plan.py`).
4. It opens each paper, clicks the PDF, waits about 30 seconds, and files the download under its PMID by
   reading the DOI printed inside (`screen/fetch_collect.py`). On a login page it stops and asks you to log in;
   it never sees or stores your credentials. A paywall is marked "no access" and skipped. A CAPTCHA or
   rate-limit page stops the loop for ten minutes. After 50 papers it pauses. The 143 melanoma result papers
   take about an hour and a half of browser time, and you can walk away.
5. It packs the folder: `out/<name>-papers-<date>.zip` with the PDFs and a manifest (`screen/pack.py`). You hand
   that to the one person who asked, privately.

Any CSV with a `pmid` column is a valid list, so a researcher working on another condition, or another audit,
sends you theirs and the same loop runs.

## The screen, if you want to run it yourself

`./run.sh` runs the checks on the folder: image reuse (SIFT with mirrored and inverted variants, RANSAC),
copy-move inside a panel, survival curves read from the PDF's vector drawing (duplicated step patterns, more
drops than patients at risk, curve median vs stated median), repeated curve ink, gel splice lines and duplicated
bands, statcheck (Handmer's port of Nuijten et al.), hazard and odds ratios against their own confidence
interval, "k of n (%)" arithmetic, paper-mill and chatbot phrases, text shared between papers, and the abstract
against the ClinicalTrials.gov record (enrollment, primary endpoint, hazard ratio). Claude Code reads every
flagged composite and answers a fixed question, innocent explanation first. `screen/bundle.py` writes
`out/findings.json` and `out/REPORT.md`: PMIDs, numbers, verdicts, no PDF, no image, no local path.

The statcheck, Carlisle, text-pattern and seeded-RNG modules are copied from Casey Handmer's
[figure-screen](https://github.com/CHandmer/figure-screen) (MIT, see `screen/ext/handmer/NOTICE.md`). The
image matching, curve reading and registry comparison come from the screen running on our Mac mini for the
melanoma corpus; this package is the PDF-only version with the model judge replaced by Claude Code's own eyes.

## What is tested and what is not

The scripts are tested end to end: the plan, the collector (a fresh download filed under its PMID by the DOI
printed inside), the status marks, the zip, and the full screen on seven open-access PDFs. The browser loop was
tested on 2026-12-28 with a DevTools-driven Chrome, no login, on open-access articles: Wiley went through the
whole path (article page, PDF link, viewer, download, collected under its PMID). Elsevier, Oxford Academic and
ASCO put a Cloudflare "verify you are human" box in front of a browser driven by automation; the person has to
click it, Claude never does. In your own Chrome through the Claude in Chrome extension that check usually passes
on its own, but we have not run the loop with a real library login yet. If you do, open an issue and say what
happened: that is the test we need.

## Rules

- Only papers you can read under your own access. The loop opens one paper, waits, opens the next: a reader
  with a licence, not a crawler. No shadow libraries, no parallel downloads, no credentials typed or stored.
- The zip goes to the one person who asked for those papers, privately. Not posted, not hosted, not sent to
  a list.
- Wording in the screen's output: "the same image under different labels", never "fraud" or "manipulation".
  An automated matcher and one model read are not a finding. A person comparing the originals is.

## Run it

Python 3.11 or later, [Claude Code](https://claude.com/claude-code), and the Claude in Chrome extension or
computer use in the Claude desktop app for the automatic fetch.

```
git clone https://github.com/Victor777777/trial-paper-screen
cd trial-paper-screen
./install.sh
claude
```

then `/paper-screen`. The whole procedure Claude Code follows is `.claude/skills/paper-screen/SKILL.md`.

Melanoma papers go to [@iamtheobserver1](https://x.com/iamtheobserver1) on X. Questions: open an issue.
MIT licence.
