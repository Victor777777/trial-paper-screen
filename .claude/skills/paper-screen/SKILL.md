---
name: paper-screen
description: Fetch clinical trial papers through the user's own library access with their browser or computer, one every 30 seconds, run the integrity screen (image reuse, survival curves, recomputed statistics, abstract vs registry), read the flagged items yourself, and bundle findings that contain no PDF and no image. Use when the user says /paper-screen, asks to screen papers, check figures, fetch the melanoma papers, or help with the TrialsAlert screen.
---

# Paper screen

You are running an integrity screen over clinical trial publications on the user's own machine. The user has
access to papers that are behind a paywall for everyone else, through a university or hospital login. You fetch
them through their browser, with their session, at a human pace. The PDFs stay here. What leaves is
`out/findings.json` and `out/REPORT.md`: PMIDs, numbers and verdicts.

Wording rule, everywhere, in every file and every message: "the same image under different labels",
"the p printed does not follow from the interval", "the abstract and the registry disagree". Never "fraud",
"manipulation", "fabricated" or "misconduct". Nothing here is a finding until a person has compared the originals.

Paths below are relative to the repository root. `PY` means `.venv/bin/python -I`.

## 0. Setup (once)

```
./install.sh
```

creates `.venv`, installs the requirements and links this skill into `~/.claude/skills`.

## 1. Which tool fetches the papers

Check, in this order, which browser or desktop tool you have in this session:

1. **Claude in Chrome** (tools named `mcp__claude-in-chrome__*`, or a single `enable__mcp__claude-in-chrome`
   tool to switch it on): the user's real Chrome, with their library session already in it. Best choice.
2. **Computer use** (`mcp__computer-use__*` or `mcp__remote-devices__computer_*`, or an enable tool): their
   desktop; you open their usual browser and work in it. Second choice.
3. **The built-in browser** (`mcp__Claude_Browser__*`): a separate browser with no session. Works only if the
   user logs in to their library inside it first.
4. None of these: tell the user the fetch is by hand (section 2b) and offer to set the tool up: the Claude in
   Chrome extension, or computer use in the Claude desktop app.

Load the matching skill (`chrome-browser`, `computer-use`, `built-in-browser`) if one is listed, and follow its
access rules. Never type, read or store the user's credentials: when a login page appears, stop and ask the user
to log in, then continue.

## 2. Get the papers into `inbox/`

The target list is `targets/melanoma_wall_list.csv` (1,346 melanoma trial papers with no open copy). The
`priority` column puts the 143 result papers first; `targets/melanoma_wall_results.csv` is those 143 alone.
Start with the 143 unless the user says otherwise.

### 2a. Automatic fetch (the normal path)

Ask the user two things: whether they have a library proxy prefix (it is in the address bar when they open any
article through their library: `https://login.ezproxy.<school>.edu/login?url=` or a host like
`doi-org.<proxy host>`), and whether their browser saves downloads to `~/Downloads` without asking (if it
asks, they should turn that off for the session).

Build the plan:

```
PY screen/fetch_plan.py --targets targets/melanoma_wall_results.csv --data data --inbox inbox --proxy "<prefix or empty>"
```

Then loop. For each item from `PY screen/fetch_collect.py --data data --inbox inbox --next`:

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

Stop the loop after 5 failures in a row and report. The whole 143 takes about an hour and a half of browser
time; the user can leave. The plan and the status survive restarts: rerun `fetch_plan.py`, it skips what is
already in the inbox or marked.

### 2b. By hand (no browser tool)

Give the user the links in batches of 20 (`pubmed` and `publisher` from `data/fetch/plan.json`). They save
each PDF into `inbox/` as `PMID<number>.pdf`; any file name works when the DOI is printed on the first pages.
After each batch, `PY screen/fetch_collect.py --data data --inbox inbox` sorts whatever landed in `~/Downloads`.

Only papers the user is entitled to read. Do not fetch from shadow libraries, do not accept PDFs the user did
not obtain under their own access, and never copy a PDF out of this folder.

## 3. Run the checks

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
and continue with the next script by hand with `PY screen/<script>.py --data data`.

## 4. Read the review queue yourself

`data/review/queue.json` lists every candidate that needs eyes, with a composite image and the exact question.
For each item, in order:

1. `PY screen/review_record.py --data data --show N` prints the question and the composite path.
2. Read the composite image with your image-reading tool and answer the question in the JSON shape it asks for.
   Give the innocent explanation first; most matches are a declared raw-versus-annotated pair, a shared control
   arm, a zoom of the same field, or two crops of one figure. Be strict: same axes with different points is "no".
3. `PY screen/review_record.py --data data --n N --verdict '<json>'`

Read every item of priority 1 and 2. If the queue is long (over 150), tell the user the count and ask whether to
go on or to cap it with `--max-items`. Do not skip the clones, km and blots items: they are few.

## 5. Report and bundle

```
PY screen/report.py --data data
PY screen/bundle.py --data data --target targets/melanoma_wall_list.csv
```

Then tell the user, in plain words: how many papers were fetched, how many had no access, how many went
through the checks, how many items you read, what you called "yes" or "partial" and why, and the registry
disagreements. Point them to `out/REPORT.md`. Check that `out/findings.json` names no local path and holds no
image before they send it.

The findings go back to the screen's maintainer as a GitHub issue on this repository with `out/findings.json`
attached, or by direct message on X to @iamtheobserver1. The PDFs never go anywhere.

## If asked what this is

Part of TrialsAlert's registry-to-paper screen: every paper cited by a registered trial of one condition is
checked against the trial's registry record and against itself. The open-access half runs on the maintainer's
machine; this skill lets anyone with legitimate access run the same checks on the paywalled half, so the
screen covers the papers that report the results, not only the ones that happened to be free.
