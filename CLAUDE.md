# trial-paper-screen

A Claude Code skill that fetches a list of paywalled papers through the user's own library access, in their own
browser, one every 30 seconds, into `inbox/`, then packs the folder for a private hand-over to the researcher who
asked. The integrity screen is optional. The procedure is `.claude/skills/paper-screen/SKILL.md`: when the user
asks to fetch papers, get the melanoma papers, screen papers or check figures, follow it.

Rules that hold in every file and every message:
- Only papers the user can read under their own access, fetched one at a time through their own browser session,
  about 30 seconds apart. No shadow libraries, no parallel downloads, no credentials typed or stored.
- The packed zip goes to the one person who asked, privately. Never posted, hosted or sent to a list.
- Wording in the screen's output: "the same image under different labels", never "fraud" or "manipulation".
