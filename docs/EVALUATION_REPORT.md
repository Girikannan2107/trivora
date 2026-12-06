# Evaluation report (SAMPLE data)

Engines: LLM off (extractive answers), embeddings `hashing-lexical:768`. Run id `65ac8431-ff04-44bb-aec1-09c86136742c`.

## Ask Echo

| Split | Questions | Evidence decision | Source recall | Citation precision | Key fact in answer |
|---|---|---|---|---|---|
| tune | 12 | 100% | 100% | 68% | 100% |
| held_out | 12 | 92% | 100% | 70% | 100% |
| all | 24 | 96% | 100% | 69% | 100% |

Vector-only baseline (same questions):

| Split | Evidence decision | Source recall | Key fact |
|---|---|---|---|
| tune | 100% | 90% | 90% |
| held_out | 100% | 100% | 100% |
| all | 100% | 95% | 95% |

Retrieval recall@5 over 20 answerable questions: hybrid **100%**, vector-only 95%.

### Per question

| Id | Split | As | Evidence ok | Source found | Key fact | Cited |
|---|---|---|---|---|---|---|
| q01 | tune | manager | yes | yes | yes | paykirana-01-decision-northbank-api.md, paykirana-04-board-note-switch-to-credilink.md |
| q02 | tune | manager | yes | yes | yes | paykirana-01-decision-northbank-api.md, paykirana-04-board-note-switch-to-credilink.md |
| q03 | tune | mentor | yes | yes | yes | vitallink-04-field-report-telemetry-fix.docx |
| q04 | tune | manager | yes | yes | yes | vitallink-02-mentor-review-transcript.txt, vitallink-03-cough-screening-retrospective.md |
| q05 | tune | manager | yes | yes | yes | greenhaul-03-pause-retrospective.docx |
| q06 | tune | founder | yes | yes | yes | agrosense-01-onboarding-brief.md, agrosense-02-mentor-sync-transcript.txt |
| q07 | tune | manager | yes | yes | yes | learnloop-01-kickoff.md, learnloop-02-update-december-2025.txt |
| q08 | tune | manager | yes | - | - | — |
| q09 | tune | founder | yes | - | - | — |
| q10 | tune | manager | yes | yes | yes | paykirana-02-pilot-plan.eml, paykirana-03-update-march-2026.md, paykirana-04-board-note-switch-to-credilink.md |
| q11 | tune | manager | yes | yes | yes | hub-03-demo-day-retro-transcript.txt, hub-04-mentor-council-notes.md, paykirana-05-mentor-review-transcript.txt |
| q12 | tune | manager | yes | yes | yes | greenhaul-01-kickoff.md, greenhaul-02-grant-not-renewed.eml, hub-02-policy-update-ev-subsidy.md |
| h01 | held_out | manager | yes | yes | yes | vitallink-01-kickoff-review.md |
| h02 | held_out | manager | yes | yes | yes | vitallink-04-field-report-telemetry-fix.docx |
| h03 | held_out | founder | yes | yes | yes | learnloop-01-kickoff.md, learnloop-03-engagement-report.md |
| h04 | held_out | manager | yes | yes | yes | paykirana-01-decision-northbank-api.md, paykirana-04-board-note-switch-to-credilink.md, paykirana-05-mentor-review-transcript.txt, vitallink-03-cough-screening-retrospective.md |
| h05 | held_out | founder | NO | - | - | agrosense-02-mentor-sync-transcript.txt, hub-01-programme-handbook.md |
| h06 | held_out | manager | yes | yes | yes | hub-04-mentor-council-notes.md, paykirana-04-board-note-switch-to-credilink.md, vitallink-02-mentor-review-transcript.txt |
| h07 | held_out | mentor | yes | yes | yes | agrosense-03-update-september-2026.md, agrosense-issue-morning-data-gaps.md |
| h08 | held_out | manager | yes | yes | yes | vitallink-03-cough-screening-retrospective.md |
| h09 | held_out | manager | yes | - | - | — |
| h10 | held_out | manager | yes | yes | yes | agrosense-04-pilot-metrics-october.csv, vitallink-01-kickoff-review.md |
| h11 | held_out | manager | yes | yes | yes | greenhaul-03-pause-retrospective.docx |
| h12 | held_out | founder | yes | yes | yes | agrosense-01-onboarding-brief.md, hub-01-programme-handbook.md |

## Forgotten Knowledge Discovery

10 of 10 cases fully right · recall 100% · precision on labelled look-alikes 100% · look-alikes rejected 100% · every applicable match cites evidence: yes.

| Case | Kind | Right | Found applicable | Expected | Must reject |
|---|---|---|---|---|---|
| d01 | issue | yes | vitallink-04-field-report-telemetry-fix.docx | vitallink-04-field-report-telemetry-fix.docx | learnloop-03-engagement-report.md |
| d02 | issue | yes | vitallink-04-field-report-telemetry-fix.docx | vitallink-04-field-report-telemetry-fix.docx | learnloop-03-engagement-report.md |
| d03 | issue | yes | — | — | vitallink-04-field-report-telemetry-fix.docx |
| d04 | idea | yes | greenhaul-02-grant-not-renewed.eml, greenhaul-03-pause-retrospective.docx | greenhaul-03-pause-retrospective.docx | — |
| d05 | idea | yes | — | — | greenhaul-03-pause-retrospective.docx |
| d06 | idea | yes | greenhaul-02-grant-not-renewed.eml, greenhaul-03-pause-retrospective.docx | greenhaul-03-pause-retrospective.docx | — |
| d07 | issue | yes | — | — | vitallink-04-field-report-telemetry-fix.docx |
| d08 | issue | yes | vitallink-04-field-report-telemetry-fix.docx | vitallink-04-field-report-telemetry-fix.docx | — |
| d09 | issue | yes | learnloop-03-engagement-report.md | — | — |
| d10 | idea | yes | vitallink-03-cough-screening-retrospective.md | vitallink-03-cough-screening-retrospective.md | — |

## Organisational memory

* Supersede proposals: 1/1 expected found, 1 proposed (precision 100%).
* Contradiction proposals: 1/1 expected found, 1 proposed (precision 100%).
* Cemetery: 3/3 expected records with the right reason category (4 records in total).

## Leak test

774 checks across 10 users: **no leaks**.

## Leak test — F1–F5 (shared knowledge layer)

333 checks across 10 users: **no leaks**.
