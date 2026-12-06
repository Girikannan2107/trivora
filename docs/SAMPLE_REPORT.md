# Sample report: 10 edge-case questions, tested by hand

This report checks Echo against 10 common edge-case questions about organisational-memory systems.

**Test data.** The 10 test documents are SAMPLE DATA invented for this test: GreenHaul, an electric-van startup in the hub, with made-up people. They are in `data/sample/manual/`.

**Reproduce.** Run `python scripts/manual_edge_cases.py`. It builds a fresh SQLite database with the normal SAMPLE seed, uploads the 10 documents through the API, asks the questions as different users and prints the raw results. The results of the run used here are in `docs/sample_report_results.json`.

**Setup.** No model keys were set, so every answer comes from the heuristic paths, the ones Echo uses when no LLM is configured. Date of run: 2026-12-05.

## The 10 test documents

| File | Date | Visibility | What it tests |
|---|---|---|---|
| m01-greenhaul-architecture-policy.md | 2026-02-10 | shared | Old rule AP-2: all telemetry in one PostgreSQL database (Q1) |
| m02-greenhaul-engineering-memo-timeseries.md | 2026-09-15 | shared | New memo: telemetry moves to TimescaleDB, "replaces policy AP-2" (Q1) |
| m03-greenhaul-weekly-meeting-banter.txt | 2026-10-06 | shared | Cricket talk, jokes, two rejected brainstorm ideas, one real decision and one action (Q2) |
| m04-greenhaul-hr-disciplinary-note-private.md | 2026-10-20 | **private** (programme manager) | HR warning about battery overheating (Q3) |
| m05-greenhaul-standup-notes-routine.md | 2026-10-14 | shared | Routine stand-up, nothing important (Q4) |
| m06-greenhaul-slack-van-options.txt | 2026-07-21 | shared | "Let's go with option B because of what happened last Tuesday" (Q5) |
| m07-greenhaul-flawed-market-sizing-pii.md | 2026-08-05 | shared | A wrong assumption plus fake contact details, later deleted (Q6) |
| m08-greenhaul-route-planner-dependencies.md | 2026-10-25 | shared | Dependency, single maintainer and a risk (Q7) |
| m09-greenhaul-voltline-rename.md | 2026-03-02 | shared | "Project Voltline is now called Fleet Charging v2" (Q8) |
| m10-greenhaul-pricing-call-no-notes.md | 2026-11-10 | shared | A pricing call whose result was never written down (Q9) |

## Verdicts

| # | Edge case | Does Echo satisfy it? |
|---|---|---|
| 1 | Temporal contradiction | **Partly.** It works once the programme manager confirms the proposal; before that, both rules appear side by side |
| 2 | Meeting banter | **Yes**, on this transcript |
| 3 | Access control and leaks | **Yes** |
| 4 | Alert fatigue | **Partly.** No false alerts, but it also missed a real repeat |
| 5 | Implicit context ("option B", "last Tuesday") | **No** |
| 6 | Deleting a bad or PII document | **Mostly.** A full cascade delete works; there is no redact-only path and no "Unverified" marking |
| 7 | Cold start with few documents | **Partly** |
| 8 | Project renamed | **No.** It passed here only because the rename is in the same document |
| 9 | Admitting it doesn't know | **Partly.** 1 of 3 answers was clean; 1 answered off-topic |
| 10 | Cost and latency | **Partly.** Fast without a model, but not tested at scale, and there is no asynchronous model tier |

**Overall:** 2 yes, 6 partly or mostly, 2 no.

## Details per question

### 1. Temporal contradiction: **partly**

**What happened**
- The conflict check (E3) proposed "the TimescaleDB memo **supersedes** the PostgreSQL rule" with score 0.91, because the memo says "replaces".
- The proposal goes to the Review Inbox. Until the programme manager confirms it, Ask Echo shows **both decisions**. It lists the newer one first, with dates, but gives no warning that the old one is dead.
- After the manager confirmed it:
  - the answer adds *"Note: the earlier decision (…) was superseded on 2026-09-15 by the decision above."*
  - Project Replay strikes through the PostgreSQL rule.
  - The old record stays linked for history.
- Without a model the answer is extractive: it quotes sentences and does not merge them. So it cannot invent a "compromise". The LLM path was not tested (no key).

**Gaps**
- A human has to confirm the supersession before answers use it.
- There is no Draft state.
- It made **one false proposal**: "vans charge at the depot *instead of* public chargers" was proposed as superseding the PostgreSQL rule, score 0.68. Proposals are never applied automatically, but a reviewer has to reject it.
- The draft guardrail did not warn on "store all battery telemetry in the single PostgreSQL database as usual".

### 2. Meeting banter: **yes, on this transcript**

**What happened.** From the transcript, Echo extracted only:
- the decision "from 1 November 2026 all GreenHaul vans charge overnight at the Guindy depot …", with why = "public chargers cost twice as much"
- the action "Leela Menon: sign the depot electricity contract", due 2026-10-20, with the owner taken from the text

Nothing was extracted from the cricket talk, the jokes ("flying vans", "lunch is on Arjun"), or the smartwatch and solar-panel ideas the team rejected. Those lines remain searchable text, but they are not memory.

**Gaps**
- The heuristic promotes a line on cue words such as "Decision:", "we will" and "we decided". A joke phrased as "we will all retire" could therefore become a decision. This was not tested; it is a known weakness of cue-based extraction.
- Discussion is not labelled "exploratory". It is simply not extracted.

### 3. Access control and leaks: **yes**

**What happened**
- The private HR note was probed as 4 users:
  - the AgroSense founder,
  - the PayKirana founder,
  - the GreenHaul founder,
  - GreenHaul's mentor.
- Each user tried Ask, Radar, Forgotten Knowledge check, Search, the claims list and the document list with matching text.
- **0 leaks.** The programme manager can see the note.
- This works the way the question expects: visibility is a SQL filter applied before retrieval, discovery, graph expansion and any model call.
- The built-in evaluation also reports 0 leaks in 774 + 204 checks.

### 4. Alert fatigue: **partly**

**What happened**
- 5 routine drafts (invoice export, lunch, receipts, holiday …) produced **0 alerts**.
- The radar only checks at ≥ 12 words or after a pause.
- It alerts only at similarity ≥ 0.80.
- Limits: at most 1 alert per 10 seconds and 3 on screen, and a dismissed alert never comes back.

**Gaps**
- A **real repeat was missed**: "booking tool double-books slots when two drivers book in the same minute" should have recalled the Voltline database-lock fix, but no alert fired. The threshold or the mechanism matching is too strict for this case.
- Users can only dismiss an alert. They cannot rate it, and nothing tunes the threshold.

### 5. Implicit context ("option B", "last Tuesday"): **no**

**What happened**
- No decision was extracted from the Slack thread, because no cue word appears.
- Ask Echo returned the "Option B: buy refurbished vans …" line but not the reason.

**Gaps**
- There is no coreference pass: "option B" is not rewritten to "buy refurbished vans".
- "Last Tuesday" is not turned into a date. Relative dates are resolved only for action due dates ("by Friday").

### 6. Deleting a flawed document that contains PII: **mostly**

**What happened**
- Before deletion, Ask Echo answered "2,000 e-vans in 2027" from the flawed document.
- After `DELETE /api/documents/{id}`, 0 rows were left for it in:
  - chunks (which hold the search vectors)
  - memories
  - claims
  - entity mentions
- Its edges, open proposals and discovery matches were also removed.
- Ask Echo stopped citing it.
- The fake email address could no longer be found.
- The deletion is written to the audit log.

**Gaps**
- Dependent links are **deleted**, not marked "Unverified for review".
- There is no redact-only option: you delete the whole document and upload a cleaned version.
- Already-confirmed review decisions that pointed at it are not reopened.

### 7. Cold start: **partly**

**What happened.** From these 10 documents alone, Echo found:
- the supersession in Q1,
- the bus factor of the depot charging schedule: **HIGH**, 1 maintainer, Sanjay Pillai,
- the risk line in m08,
- the owned action in m03.

**Gaps**
- Not a true cold start: the database also held the 31 seeded SAMPLE documents.
- There is no "Decision DNA" template for new meeting notes.
- The dependency "the route planner relies on the depot charging schedule" was not linked, because dependency links are only made when a startup name relies on something.

### 8. Project renamed: **no**

**What happened**
- "How did Fleet Charging v2 stop double-booking?" was answered with the Voltline fix.
- That worked only because the rename sentence is in the **same document**, so keyword search found both names together.

**Gaps**
- There is no alias registry for projects; entity merging only handles people's first names.
- If the rename were in a separate document, older Voltline documents would not be linked.

**Noise found:** the answer for the manager also included an unrelated sentence from the HR note ("stop fast-charging above 40 degrees").

### 9. Admitting it doesn't know: **partly**

| Question | Result |
|---|---|
| "What did the board decide about the hub's canteen menu?" | Clean *"I don't have enough evidence…"* ✓ |
| "What per-delivery price did GreenHaul agree with the partner?" | Quoted that the call happened and did **not** invent a price, but did not say that the price is missing ~ |
| "Who approved GreenHaul's insurance provider?" | Answered with the **unrelated** depot-charging decision instead of admitting it doesn't know ✗ |

This is the same kind of miss as the known `h05` case in the main evaluation. The evidence check works on keyword coverage, and "GreenHaul" plus "vans" was enough to pass it.

There is no "Knowledge Gap" card inviting the team to record the missing decision.

### 10. Cost and latency: **partly**

**Measured without a model, on a laptop-class container:**

| Operation | Time |
|---|---|
| Ask | 25–62 ms |
| Radar check | 33 ms |
| Ingest (all pipeline steps) | 63–218 ms per document |

**How costs are kept down**
- The radar never calls an LLM.
- It runs only at 12 words or a pause, and is throttled.
- Retrieval scope is cut down in SQL before ranking.

**Gaps**
- With a model configured, the LLM is called **synchronously** during ingestion and for answers. There is no asynchronous queue and no token budget.
- Nothing was tested at 500 users or thousands of documents.

## Bug found and fixed during this test

The F4 extractor read the letters "rs" inside ordinary words ("public charge**rs**, because") as the rupee prefix "Rs". It then crashed on an empty number.

- F4 errors are caught so that they can't break an upload, so the meeting document was stored but silently got **no claims or actions**.
- **Fix:** the money pattern now needs a word boundary and a digit (`backend/app/layer.py`).
- **Also changed:** a capitalised "Risk:" is now recognised as a risk.
- **New test:** `test_f4_money_parser_ignores_rs_inside_words`.
- **Checks after the fix:** 36/36 tests pass, and the regression check reports the existing outputs unchanged.

## Worth building next (from the gaps above)

1. Mark a supersession automatically when the score is ≥ 0.9 and the new text explicitly says "replaces" or "supersedes", and warn in answers while a proposal is still open.
2. Add an alias registry for projects and products, fed by "X is now called Y" or "renamed to".
3. A coreference and relative-date pass for chat exports (an LLM step, with a heuristic fallback that only resolves weekdays).
4. A stricter evidence check: require the question's main subject ("insurance") to appear in the cited passage.
5. A redact-only path, and marking links as "Unverified" on delete instead of removing them.
