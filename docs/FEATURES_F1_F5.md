# F1–F5: added without changing E1–E3

This document is the step-by-step process used to add five memory features to Echo. It also explains how each step was checked. All the examples use the incubation-hub SAMPLE data.

| Existing feature (frozen) | In Echo |
|---|---|
| E1 Forgotten-solution retrieval | Forgotten Knowledge (`discovery.py`) |
| E2 Decision-intelligence Q&A | Ask Echo (`ask.py`) |
| E3 Conflict detection | supersede / contradiction proposals (`memory.py`) |
| E4 Cross-team dependency linking | did not exist before. It is now provided by the layer's `depends_on` edges (step 2) |

**Rule:** when a new feature and an existing one both apply, the existing output is returned unchanged in `existing_feature_output`, and the new output is attached beside it. In Ask Echo the answer is unchanged, and the new sections arrive in a separate `extras` field.

---

## Step 0: Freeze the existing outputs (regression baseline)

Before any change, `python -m app.regression --write` recorded the following from a fresh SAMPLE database in `eval/regression_snapshot.json`:
- the exact answer text, citations and evidence decision for all 24 Ask Echo evaluation questions
- the 10 discovery verdicts
- the memory-link counts
- recall@5
- the leak list

`python -m app.regression --check` repeats this and fails on any difference. Test **T7** runs it. It passed after every step below, including after the 4 new SAMPLE documents were added (two document wordings were adjusted so that E3 did not produce a false link on new data; E3 itself was not changed).

## Step 1: SAMPLE data for the scenarios

Four documents were added to `data/sample/seed/`. A fifth, used only by T5 at upload time, is in `data/sample/f4/`. All are labelled SAMPLE.

| File | Date | Used by |
|---|---|---|
| `hub-05-seed-fund-policy-sf-12.md` | 2026-01-12 | Policy SF-12: founders may approve up to INR 50,000 |
| `hub-06-finance-review-chat-export.txt` | 2026-10-27 | From 2026-11-01 the limit is INR 20,000. SF-12 is not cited (**implicit supersession**) |
| `hub-07-investor-crm-handover.md` | 2026-08-12 | Meera Iyer maintains the investor CRM; Rohan Das **left the hub**; 3 startups rely on it |
| `hub-08-lab-access-meeting-transcript.txt` | 2026-11-03 | Biometric access supersedes LAB-3; *Meera Iyer to email every founder … by Friday* |
| `f4/hub-09-maker-lab-night-review.md` | 2026-11-21 | Two teams locked out: they *never received the biometric enrolment email* |

## Step 2: Shared knowledge layer (`app/layer.py`, four new tables)

The four new tables are `entities`, `entity_mentions`, `claims` and `layer_edges`. Existing tables were not altered.

**How claims are built:**
- **Mirrored claims.** Decisions, root causes, resolutions, lessons and facts are mirrors of the memory units the existing pipeline already extracted (`claims.memory_id`). Their superseded status is read live from E3's data, so there is no private copy.
- **New claims.** F4 adds actions, rules with values, risks, dependencies, ownership, departures and policy ids.

**How current truth is decided:**
- The current truth is the latest non-superseded claim by `effective_date`, not by file date.
- A newer rule with the same subject and a different value, which does not cite the old policy id, is an **implicit supersession**. Its confidence is 0.88 when the subject overlap is ≥ 0.6, and otherwise 0.75.
- Partial scope ("only for …") is stored in `scope`.

**Entities:**
- Names are merged on an exact name or alias. A first name alone ("Karthik") merges only when exactly one person matches; otherwise it is kept separate with confidence 0.6.
- **Departed** is set only from explicit text ("left the hub", "resigned").

**Visibility:**
- Every read filters `document_id` in SQL with the caller's visible-document sub-select.
- A supersession, a departure or a *missed* status is shown only when the document that establishes it is visible to the reader.

## Step 3: F4, the extractor (runs on upload and on chunk edit)

A new last pipeline step, `claims (F4)`, runs after all existing steps. Any error there is caught, so ingestion and the existing steps are never affected.

What it does, in order:
1. Reads metadata: author, attendees and speakers.
2. Mirrors the memory units.
3. Runs a sentence pass for actions, rules, risks, ownership, dependencies and departures.
4. Writes the entities.
5. Links rule supersessions.
6. Runs the missed-action check in both directions.
7. Builds the report. E3 has already run as the existing `link` step; its proposals for the document are included unchanged.

**Actions:**
- The owner is stored only when it is named in the text: "Meera Iyer to …", or a speaker saying "I will …". Otherwise the owner is empty.
- Relative due dates are resolved against the **document's date**. "By Friday" on 2026-11-03 gives 2026-11-06.

**Missed actions:** an open action counts as missed when all three of these hold:
- its due date has passed,
- a later document shares at least 2 subject terms with it,
- that later document contains a negative cue ("never received", "were not told", "locked out" …).

The action is then marked missed with confidence 0.80, evidence from both documents, and a `caused_by` edge.

## Step 4: F1, Déjà Vu radar (ambient, `POST /api/radar`)

**When it fires:** at ≥ 12 words, or after a 1.5-second pause (enforced in the browser; the server refuses shorter drafts unless `paused`).

**How it matches:**
1. Extracts a signature from the draft: symptom, component, technology, proposed action.
2. Reuses E1's mechanism matcher **read-only**. Nothing is stored and nobody is notified.
3. Adds keyword overlap on component names.

**When it alerts:**
- only at similarity ≥ 0.80,
- only when the past fix is not superseded,
- at most 1 alert per 10 seconds per session and 3 on screen,
- never repeating a dismissed alert (`POST /api/radar/dismiss`).

## Step 5: F2, guardrail and autopsy

**F2a, guardrail** (the same draft call). It flags three things:
1. a value reused from a superseded rule,
2. a contradiction of a current rule,
3. a reversal of a current decision without citing it.

It also flags a decision that was already replaced.

**F2b, autopsy** (`GET /api/autopsy`, and `extras.autopsy` on "why / what changed / history" questions). It lays out:
1. original context,
2. alternatives rejected,
3. trade-offs,
4. what happened, from later documents only,
5. the verdict: REVERSED, PARTIALLY HELD, HELD UP or TOO EARLY,
6. the lesson.

A missing part is reported as `not found in knowledge base`.

## Step 6: F3, bus factor (`GET /api/busfactor`)

- For each system or policy, the bus factor is the number of distinct **active** owners and maintainers. Departed people count as 0.
- Risk: ≤ 1 person is HIGH, 2 is MEDIUM, ≥ 3 is LOW. The risk goes up one level when 2 or more projects depend on the unit.

## Step 7: F5, time machine (`GET /api/replay?topic=&as_of=`)

- Collects the topic's claims and sorts them by effective date.
- Labels each event with a phase: problem, decision, rollout, dependency/blocker, change/reversal or current state.
- Strikes through superseded states.
- With `as_of`, the snapshot shows only claims effective on or before that date, and treats a claim as superseded only if it was superseded by then.

## Step 8: Routing and envelope (`POST /api/assist`)

Routing order:
1. upload → F4
2. draft → F1 + F2a
3. why / what changed → E2 + F2b
4. who owns / single point of failure → F3
5. timeline / replay → F5
6. otherwise → the existing behaviour

**Response format:** every new endpoint returns the envelope:

```json
{"mode": "...", "summary": "...", "items": [...], "existing_feature_output": ..., "warnings": [], "not_found": []}
```

**Self-check:** before anything is returned, an item is dropped if it has no filename + date citation or if its confidence is below 0.60. Items at 0.60–0.84 are labelled *possible*; items at ≥ 0.85 are labelled *fact*.

## Step 9: Screens

- **Draft Radar:** shows F1 and F2a live as you type. The radar also appears under Library → Paste text.
- **Bus Factor:** shows F3.
- **Project Replay:** shows F5, with a "state on" date.
- **Ask Echo:** shows a collapsible *Decision autopsy / Bus factor / Project replay* section under the unchanged answer.
- **Library document drawer:** a new *Claims, actions and supersessions* section shows the F4 report.

## Step 10: Acceptance tests (`backend/tests/test_features.py`)

| Test | Hub scenario | Result |
|---|---|---|
| T1 | A draft about gateways going silent at night plus a modem retry → F1 cites `vitallink-04-field-report-telemetry-fix` (watchdog, store-and-forward, lesson), similarity 0.97; the 12-word gate, throttle and dismissal are also tested | pass |
| T2 | Draft "approve seed-fund purchases up to INR 50,000" → F2a: *Outdated, INR 20,000 from 2026-11-01 (hub-06); SF-12 still says 50,000*, implicit, 0.88. Also flags a reused Northbank decision | pass |
| T3 | "Why did PayKirana leave Northbank?" → verdict **REVERSED**, citing paykirana-01 and paykirana-04; the Ask answer text is identical with and without the extras | pass |
| T4 | "Single point of failure for the investor CRM?" → **HIGH**, bus factor 1, active Meera Iyer, departed Rohan Das, used by 3 startups | pass |
| T5 | Upload `hub-09` → F4 flags *Meera Iyer: email every founder the biometric enrolment steps (due 2026-11-06)* as **missed**, 0.80, citing hub-08 and hub-09 | pass |
| T6 | "PayKirana credit lines" → events in date order, Northbank decision before the CrediLink switch (change/reversal) and struck through today; the snapshot for 2026-03-15 holds the Northbank decision and nothing about CrediLink | pass |
| T7 | Regression snapshot (all 24 answers, 10 discovery verdicts, memory, retrieval, leaks) unchanged | pass |

Additional checks:
- **Leaks:** the evaluation now also checks the new features (`layer_leaks`): 204 checks across 10 users, no leaks. The original 774 checks still find no leaks.
- **Unrelated drafts:** 4 drafts on unrelated topics produced no radar alert.

## Known limits

- **Rules-based extraction.** Without an LLM, F4 uses patterns: "Action:", "X to … by …", "maintains", "rely on", "left the …". Free-form prose phrased differently will be missed. These patterns were written for the SAMPLE documents above, so expect lower recall on real hub documents.
- **Bus factor.** It counts only explicit ownership and maintenance statements, not everyone who wrote about a topic.
- **Radar state.** The throttle and dismissals are kept in server memory per session, and reset when the server restarts.
