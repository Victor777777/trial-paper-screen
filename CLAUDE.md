# trial-paper-screen

Integrity screen for clinical trial publications, run on the user's own machine over PDFs they are entitled to
read. The Claude Code skill that drives it is `.claude/skills/paper-screen/SKILL.md`: when the user asks to
screen papers, check figures or help with the melanoma screen, follow it.

Rules that hold in every file and every message:
- The PDFs in `inbox/` and everything under `data/` never leave this machine. Only `out/findings.json` and
  `out/REPORT.md` are meant to be sent, and they contain no PDF, no image and no local path.
- Only papers the user can read under their own access, fetched one at a time through their own browser session,
  about 30 seconds apart. No shadow libraries, no parallel downloads, no credentials typed or stored.
- Wording: "the same image under different labels", never "fraud" or "manipulation". Every item needs a human
  read of the originals before anything is said publicly.
