# Resync the About Basel corpus from the bullet bank

Repeated owner request: "I updated my bullet bank; pick it up." Done 2026-10-03 (docs PR #4) and 2026-10-04 (docs PR #6). Follow this instead of re-deriving it.

**Sources.** The bullet bank is the Google Doc "Resume Bullet Bank: Basel Abdel-Rahman" in the owner's Drive (find it with the Drive connector: `title contains 'bullet'`). The corpus is the private repo `hacka-tron/basel.engineering-docs`, under `about-me/` (`bio`, `google`, `microsoft`, `projects`, `skills`, `personal`). No About Basel text ever goes into this public repo.

**The private file is the main copy** (owner, 2026-12-28). For personal facts, `about-me/personal.md` in the private repo counts. The separate "About Me" Google Doc is left alone: don't sync it in either direction, and where the two differ, the private file is right. The bullet bank still feeds resume facts through the steps below.

**Steps.**
1. Compare the doc's `modifiedTime` with the docs repo's last commit (`gh api 'repos/hacka-tron/basel.engineering-docs/commits?per_page=3'`). If the doc is older, there is nothing to do.
2. Read the doc once with `read_file_content` (plain text, about 15 KB; not `read_doc`, whose JSON is far larger). Clone the docs repo into the scratchpad with https: `git clone -c credential.helper='!gh auth git-credential' https://github.com/hacka-tron/basel.engineering-docs.git`.
3. Diff fact by fact: dates, numbers, technologies, names. Apply them as targeted replacements in the existing prose. Keep the corpus voice: third person ("Basel…"), H2 sections whose first sentence names the company or project, front-matter tags.
4. **Never copy the doc's "Profile and application answers"** (salary, home address, application rules) or the resume formatting instructions. The corpus feeds a public chatbot. Work authorization, availability and location go in only when the owner decides (the example-answer sign-off page lists them as corpus gaps).
5. Check that every H2 section stays under 300 words. Commit in the docs repo with a repo-local identity (`git config user.name/user.email` from this repo's recent commits; the scratch clone has none). Open a PR listing the changes per file, then merge it (the owner asked for the sync).
   Then update `facts/labels.yaml` (each fact's part, place and exact quote) and `facts/fact-sheet.md`, and run `python -m eval.fact_labels <docs checkout>` from this repo until it reports nothing. A part nobody stated goes under `unclear`, never on the sheet. The owner's answers on his part are in `facts/owner-answers.md` and win over the bank (2026-12-29, #301).
6. It goes live with the next Release (any merge to `main` here, or Actions → Release, which needs the owner's click). Tell the owner which applies.
7. Follow-ups: update golden cases whose facts changed, tell any running eval agent (keep one index per comparison), and refresh draft example answers that cite the changed facts.

**Owner overrides: the corpus intentionally differs from the bullet bank here. Keep them on every resync.**
- C# is not attributed to the alerting/ticketing services; it is "his primary language at Microsoft, used across his work on core Azure services" (owner, 2026-10-04; docs PR #7).
- `google.md`: the 4 sister teams Basel mentored and onboarded used the **YouTube automation framework**, not the Java/ADB mobile framework (owner correction, 2026-10-04; the bullet bank still ties them to the mobile one).
- Sign-off page answers (2026-10-04, docs PR #8) are owner-dictated and have no bullet-bank source. Keep them: `bio.md` "What Basel is looking for next", "availability, location, work authorization, and pay" (no numbers, no address) and "Freelance and contract work"; `skills.md`'s line that AWS/Kubernetes/Terraform come from personal projects; `personal.md`'s fun facts. The voice is warm on purpose.
- `bio.md` "Basel's seniority" (operating at a senior level without the Senior title yet) and the one answer to why he is leaving and why he is looking are owner-dictated and have no bullet-bank source. The second names no employer (owner, 2026-12-28, #280) and replaced the older joke. Never drop either as "not in the bank", and never bring the older wording back.

**Owner answer rules that affect corpus wording** (also in the v17 spec): don't volunteer where Basel hasn't used something. Only a production question ("have you used X in production?") with personal-only use gets "No, but I used it extensively in my personal project X". So corpus text shouldn't add "he hasn't used X at work" lines either.
