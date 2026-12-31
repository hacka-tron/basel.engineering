# BACKLOG

Decisions, limitations and lessons. Open work lives on the board, https://github.com/users/hacka-tron/projects/8 (since 2026-12-28). Add nothing open here. The full text of the items moved in #243 is in this file's git history.

## > RESUME HERE

Read the board's **In progress** and **Needs owner** columns and each card's State section. `python3 ~/.claude/template/core/skills/kanban-board/board.py next` lists what can start. Live state: `project/SNAPSHOT.md`. History: `project/status/`. Playbooks: `orchestration/prompt-version-playbook.md`, `orchestration/corpus-resync.md`, `orchestration/token-log.md`.

## Decisions

### Product and content

- **Two topics (owner, 2026-10-09).** About Basel answers about the owner, the projects and freelance work, and its panel is the Projects grid (phone option A). About This System's panel is the diagram. The `portfolio` ingest corpus stays and only About Basel retrieval widened. An old saved Portfolio conversation is dropped, not merged. No `corpus: portfolio` golden case. Every stress tap switches to About This System.
- **Portfolio entries.** Buildpair replaced GoalBuddy (owner, 2026-10-15). `corpus/portfolio/goalbuddy.md` is `draft: true` and its images are kept, so `false` restores it. Role Runway was added (owner, 2026-12-18) and its pictures are real product screens on a made-up demo account. Keep its claims in step with job-pilot's `project/MARKETING_PLAN.md` claims table. Portfolio sources are never marked planned (prompt v22).
- **Share links (owner, 2026-10-07 and 10-08).** `?project=` and `?topic=` set the view, replaced in place, and never auto-ask the chatbot, so a shared link never spends an answer.
- **One topic per About Basel section and per approved answer** (owner rule). Retrieval indexes one chunk per section with no per-file cap. About This System answers may use up to 3 sentences. The owner signed off the approved example answers in three rounds (`eval/approved.py`).
- **RDS in About Basel is not a bug (owner, 2026-10-02).** `skills.md` describes the owner's skills, not this site's architecture. The golden case `me-site-stack` was relaxed. The no-RDS check lives in `system-length-rds`.
- **Golden cases marked `known_failure: BACKLOG item 2`** became answerable after the 2026-10-04 private corpus resync. Re-labelling them is #250.
- **Answers say "this site", not "Glassbox"** (owner, 2026-10-08, `services/glassbox/codename.py`). Contact examples use the public address.

### RAG, model and evaluation

- **Production answer model stays Nova Lite.** GPT-6 Luna is blocked for this account (2026-10-15), as were GPT-5.x/6.x, Haiku 5.5, GLM 5.3 and Kimi K3 then. DeepSeek read a bit more naturally but invented a preference. Nova 2 Lite was tested and not adopted. #244 revisits this. The branch `feat/answer-model-luna` is obsolete.
- **Do not submit Anthropic's first-time-use form on the owner's behalf.** Anthropic Haiku streaming stays blocked by it.
- **Evaluations approved 2026-10-03** within `orchestration/rag-plan-brief.md`. Judge labelling is skipped for now (tools merged in #162) in favour of an offline Claude faithfulness review.
- **RAG plan phases 9 and 11 are dropped** (owner, 2026-10-03).
- **Don't build:** rewriting every question (rewrite follow-ups only, and look up the answer cache before any rewrite), top-2 retrieval, or synthetic per-skill "cheat sheet" chunks unless retrieval still misses dual-experience answers. If ever built, generate them offline from the private docs, set `derived_from`, gate with the factuality grader and keep them private.
- **A two-call "what is being asked" step is not needed** once the source text is fixed (2026-10-15).

### Infrastructure and operations

- **The account is on the AWS Paid plan** (owner, 2026-10-05). Daily answer cap 200. Budgets are $30 account-wide (email) and $12.50 Bedrock with an automatic deny on the answer models, never Titan (#193). There is no Ops button to reverse the stop, because it needs more access than one console click saves.
- **KEDA stays off** (owner, 2026-10-02). Re-propose only if asked or the node is upgraded. The stress test runs in simulated mode.
- **Dropped (owner, 2026-10-03):** self-healing ASG (AWS alarms and daily snapshots cover it, phases 2-4 of the plan deferred), the M4 content pipeline and Google Drive, load-test numbers while KEDA is off, the About Basel to About This System fallback, and chat bubble tightening.
- **Workflows pin `ubuntu-24.04`** (release `ubuntu-24.04-arm`) on purpose. Revisit in #268.
- **Origin protection is IP-range-only.** Revisit only if abuse becomes a concern.
- **CSP is enforced** (`docs/DESIGN.md` §11), 2026-12-31. The Cloudflare Web Analytics script stays allowed (owner, 2026-12-31). Cloudflare adds it only for browser user agents, so plain curl does not show it. The log prefix stays `csp-report-only violation` and the Diagnose section title stays as it is, because changing the runbook needs a Terraform apply.
- **Private-repo edits need a Release run to go live** (Actions → Release, or any push to `main`).

## Known limitations

- **Planned-marker list.** `_PLANNED_SOURCE_SIGNAL` in `services/glassbox/api/ask.py` is keyword-based, not tense-aware. Keep live infrastructure off it and keep unbuilt work in the deep dive's last section.
- The daily budget spends a slot when generation starts, even if it fails.
- **Answer cache.** An embedding-model rollback (A → B → A) re-embeds every chunk, so model A's answers miss. That is a cold cache, not stale answers. Keep the embedding model in `answer_model_id`. A new document is picked up by an existing answer only when its 24h TTL ends.
- **Embedding models.** Switching means re-ingesting both corpora.
- **Ingest.** A MySQL commit failure after a changed document's old Redis keys were deleted leaves it unsearchable until the next ingest run. The run fails loudly and the Job's retry is usually that run.
- **Chunkers.** The Terraform chunker counts braces without stripping strings and comments. The code chunker handles only single-line decorators, and misses typed arrow functions and generics in TypeScript.
- **Secret scanner.** Some providers' token formats have no distinguishing prefix and rely on the generic high-entropy rule. Possible later: timing tests for the regex lookbehind edge cases.
- **Release pipeline.** Flux's push has no retry beyond its next reconcile. A deploy-branch sync that runs out of attempts fails visibly and waits for the next `main` push.
- **Post-deploy stream check** does not cover token spacing of a real `/api/ask` answer, because every question spends budget.
- **Frontend.** The lightbox is a native modal `<dialog>`, so Tab passes through the browser's own UI once per cycle. Project bodies ship in the JS bundle (just over Vite's 500 kB warning at #150). Some front-matter parity edge cases fail loudly in one check only (`frontend/vite-plugins/portfolio.ts`).

## Lessons

- Check memory on the first releases after KEDA returns: probe timeouts, swap in and out, and whether an in-flight SSE request survives a pod replacement.
- Nova Lite copies source wording and examples, and prompt rules alone don't stop it (`orchestration/rag-plan-brief.md` Gotchas). Fix the source text or rewrite deterministically.
