# Decisions still in force

Product decisions K1-K15 (proof of concept, automated marking with teacher fallback, local models only, tech stack kept): `docs/product/04_DECISIONS.md` (one file per decision in `docs/memory/decisions/`). Full repo history D1-D41: `docs/product/reference/DECISIONS_D1-D41.md`.

| Decision | Rule |
|---|---|
| D27 | Exactly three roles: admin, teacher, scanner. One admin activates a draft scheme once validation passes. No Gate 4. AI suggestions are a per-exam admin setting, off by default, with a written authorisation reference. Teacher and scanner access limited to assigned exams |
| Audit | Hash-chained, append-only audit log of every state change |
| Rescans | A rescan supersedes the earlier page and invalidates dependent marks, with a reason |
| Totals | Recomputed from authorised step decisions, never typed in |
| Release | Teacher signs off (finalises); admin publishes or returns |
| Ambiguity | Never scored as zero; routed to the teacher |
| OR questions | Never silently maximised; the teacher rules |
| D28 | Machine draft scores are reviewed by the teacher; only confident "award" drafts can be one-click accepted, as the teacher's own decision. To be superseded by K3/K4 (AI marks what it confidently can) in Phase 2 |
| D38 | A scheme drafted from the uploaded key is activated automatically when every validation check passes |
| D41 | Maths answers: PP-OCRv5 boxes plus TexTeller 3 as a second stage; TexTeller pilot-only; routing per exam via `exams.reader`; gates `KARMA_MATHS_MIN_CONF` 0.99 and `KARMA_MATHS_MIN_TOKEN` 0.90 |
