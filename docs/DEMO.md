# Demo script (about 5 minutes)

Every step shows something that was seen working. Before you start:

1. Start Docker Desktop, then run `uv run python -m circulartrail.api` and open http://localhost:8000.
2. Ask the questions of steps 1, 2 and 4 once. Saved replies then come back at once, and the demo does not depend on the free daily limit.
3. The answers use a free Gemini key, so never type customer data.

## The steps

| # | Do this | What the page shows | What to say |
|---|---|---|---|
| 1 | Ask "What share makes someone the beneficial owner of a company?" with the date **01-06-2020** | More than 25 percent, clause 3(a)(iv)(a)(1) of the 2016 Direction | "A compliance question always has a date. This was the rule on that day." |
| 2 | Same question, no date | More than 10 percent, clause 5(1)(iv)(a) of the 2025 Directions | "The same question today has another right answer. An ordinary RAG system mixes the two." |
| 3 | Open **Compare dates**. Document: KYC Master Direction, 2016. Clause `3(a)(iv)(a)(1)`, from 01-06-2020 to 01-06-2024 | 25 per cent crossed out, 10 percent added, and the circular of 28 April 2023 | "No language model runs here. It compares two stored wordings, so it cannot make anything up." |
| 4 | Ask "How much capital does a new NBFC need to get a licence?" | A refusal | "This is not in the KYC rules. The system says so, and does not guess." |
| 5 | Open **Quality** | Scores and speed | "I measure it, and I can explain each number and its limits." |

## If something goes wrong

- **The daily limit is used up:** do steps 3 and 5. They need no model.
- **The page does not open:** check that both Docker containers are healthy (`docker compose ps`), then start the server again.
- **Someone asks for a rule that the page gets wrong:** say it. In the final test, 92 of 110 answers were right, not all.

## Honest limits to mention

- The 2025 clause on beneficial ownership is not linked to its 2016 version, so its history says that it may be incomplete. Step 3 uses the 2016 clause for that reason.
- Only KYC rules for NBFCs (2025) and the 2016 Direction are loaded. SEBI rules are not.
- It is a research tool, not legal advice.
