---
name: paper-screen
description: Fetch a list of paywalled papers through the user's own library access, with their browser or computer, one every 30 seconds, into a folder they can hand to the researcher who asked. Optionally run the integrity screen on that folder. Use when the user says /paper-screen, asks to fetch or download papers for a study, get the melanoma papers, or help with the TrialsAlert screen.
---

# Paper screen: the fetch

You are helping someone with a university or hospital login fetch papers that a researcher cannot reach. You
work in their browser, with their session, at a human pace, and you put the PDFs in `inbox/`. At the end you
pack the folder so they can hand it to the person who asked. Running the checks here is optional (section 5).

Never type, read or store the user's credentials: when a login page appears, stop and ask the user to log in,
then continue. Only papers the user is entitled to read. No shadow libraries, no parallel downloads, one paper
at a time.

Paths below are relative to the repository root. `PY` means `.venv/bin/python -I`.

## 0. Setup (once)

```
./install.sh
```

creates `.venv`, installs the requirements and links this skill into `~/.claude/skills`.

## 1. Which tool fetches the papers, and what we learned testing it

Check, in this order, which browser or desktop tool you have in this session:

1. **Claude in Chrome** (tools named `mcp__claude-in-chrome__*`, or a single `enable__mcp__claude-in-chrome`
   tool to switch it on): the user's real Chrome, with their library session already in it. Best choice.
2. **Computer use** (`mcp__computer-use__*` or `mcp__remote-devices__computer_*`, or an enable tool): their
   desktop; you open their usual browser and work in it. Second choice.
3. **The built-in browser** (`mcp__Claude_Browser__*`) or a DevTools-driven Chrome (`mcp__chrome-devtools__*`):
   a separate browser with no session, and publishers treat it as automation. Works only if the user logs in
   to their library inside it and sits next to it (see the Cloudflare point below).
4. None of these: tell the user the fetch is by hand (section 3) and offer to set the tool up: the Claude in
   Chrome extension, or computer use in the Claude desktop app.

Load the matching skill (`chrome-browser`, `computer-use`, `built-in-browser`) if one is listed, and follow its
access rules.

Tested on 2026-12-28 with a DevTools-driven Chrome on open-access articles, no login:

- **Cloudflare.** Elsevier (Lancet, Annals of Oncology), Oxford Academic and ASCO put a "Verify you are human"
  box in front of every page when the browser is driven by automation. You never click that box: it is the
  user's to click, and Claude Code refuses it anyway. Say so before starting: "when a verify box appears, click
  it, I wait." In the user's own Chrome through the Claude in Chrome extension the check usually passes on its
  own; if it does not, the user clicks it. If a box comes back on every single page, the loop is not viable on
  that publisher that day: mark the items `captcha` and move on to the next publisher.
- **Where the PDF goes.** By default Chrome opens the PDF in its viewer instead of saving it. Two ways out: ask
  the user to switch on "Download PDFs" in Chrome (`chrome://settings/content/pdfDocuments`), after which every
  PDF link saves straight to `~/Downloads`; or, in the viewer, click its own "Download" button (it is in the
  page tree as `button "Download"`). Wiley: article page → "Download PDF" → viewer → Download → file in
  `~/Downloads`, collected under its PMID by the DOI printed inside: this full path worked. Elsevier: the
  "Download PDF" link sometimes does not react under a cookie banner; open the link's own URL
  (`.../action/showPdf?pii=...`) in the tab instead.
- **Cookie banners** sit over the page on Wiley and Elsevier: click "Reject All" or "Accept All" once per site.
- **Check every paper with `fetch_collect.py --expect <pmid>`** before moving on; it tells you whether a file
  arrived and matched. Do not trust a click.

## 2. The list and the plan

The list that ships with the repo is `targets/melanoma_wall_results.csv`: 143 papers that report the results of
registered melanoma trials and have no open copy (the full 1,346 are in `targets/melanoma_wall_list.csv`).
Any CSV with a `pmid` column works, so a researcher can send their own list.

Ask the user two things: whether they have a library proxy prefix (it is in the address bar when they open any
article through their library: `https://login.ezproxy.<school>.edu/login?url=` or a host like
`doi-org.<proxy host>`), and whether their browser saves downloads to `~/Downloads` without asking (if it
asks, they should turn that off for the session).

```
PY screen/fetch_plan.py --targets targets/melanoma_wall_results.csv --data data --inbox inbox --proxy "<prefix or empty>"
```

## 3. The loop

For each item from `PY screen/fetch_collect.py --data data --inbox inbox --next`:

1. Open `via_proxy` (or `publisher` when there is no proxy) in a tab. Wait for the page to settle.
2. Look at the page:
   - a login page of the library or publisher: stop, ask the user to log in in that window, wait for them, then
     reload the item;
   - a CAPTCHA, a "too many requests" or "unusual activity" page: stop the loop, record
     `--mark <pmid> captcha`, tell the user, and wait ten minutes before any new attempt;
   - a paywall ("Purchase", "Get access", "Subscribe", no PDF button): `--mark <pmid> no_access --note "<what you saw>"`
     and move on; the user's library does not cover this journal, nothing more to do;
   - the article page with the PDF link: click it. Names by publisher: "Download PDF" or "View PDF"
     (Elsevier, Lancet), "PDF" in the article tool bar (Wiley, ASCO JCO, AACR, Oxford, Nature, Springer,
     BMJ). If the PDF opens in the browser's viewer instead of downloading, use the viewer's download button.
3. Collect it: `PY screen/fetch_collect.py --data data --inbox inbox --expect <pmid>`. It takes the newest
   PDF from `~/Downloads`, reads the DOI printed inside, matches it to the plan and moves it to
   `inbox/PMID<pmid>.pdf`. If it reports no match, the download did not happen or the page served a
   different document: look again once, then `--mark <pmid> failed --note "<why>"` and move on.
4. Close the tab. Wait 30 seconds (vary it between 25 and 45) before the next item. This is a reader fetching
   papers one at a time under a licence, not a crawler: never open several papers at once, never go faster.
5. After 50 papers, pause 10 minutes and tell the user where you are (done, no access, failed).

Stop the loop after 5 failures in a row and report. The 143 take about an hour and a half of browser time; the
user can leave. The plan and the status survive restarts: rerun `fetch_plan.py`, it skips what is already in the
inbox or marked.

**By hand, when there is no browser tool:** give the user the links in batches of 20 (`pubmed` and `publisher`
from `data/fetch/plan.json`). They save each PDF into `inbox/`; any file name works when the DOI is printed on
the first pages, otherwise `PMID<number>.pdf`. After each batch, `PY screen/fetch_collect.py --data data --inbox inbox`
sorts whatever landed in `~/Downloads`.

## 4. Hand-over

```
PY screen/pack.py --inbox inbox --data data --name melanoma
```

writes `out/melanoma-papers-<date>.zip`: the PDFs by PMID plus a manifest (PMID, DOI, journal, year, pages, the
papers with no access, the failures). Tell the user the counts and where the zip is. It goes to the one person
who asked for these papers, privately (a direct message, a shared drive they control, an email): never posted,
never hosted, never shared with a list. For the melanoma list that is @iamtheobserver1 on X.

## 5. Optional: run the checks here

If the user would rather run the screen themselves and send only findings:

```
./run.sh targets/melanoma_wall_list.csv
```

ingest → text and stats → registry (ClinicalTrials.gov API) → panels → image pairs → copy-move → survival
curves → curve ink → blots → review queue → report. Then read `data/review/queue.json` item by item
(`PY screen/review_record.py --data data --show N`, look at the composite, answer in the JSON shape asked,
`--n N --verdict '<json>'`), then `PY screen/report.py --data data` and `PY screen/bundle.py --data data`.
`out/findings.json` and `out/REPORT.md` hold PMIDs, numbers and verdicts, no PDF and no image.

Wording in every file and message: "the same image under different labels", never "fraud" or "manipulation".
An automated matcher and one model read are not a finding; a person comparing the originals is.

## If asked what this is

Part of TrialsAlert's registry-to-paper screen: every paper cited by a registered trial of one condition is
checked against the trial's registry record and against itself. The open-access half is done; the result
papers are paywalled, and this skill is how readers with access get them to the people checking them.
