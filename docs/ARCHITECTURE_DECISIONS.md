# Architecture decisions

Each entry: context, decision, alternatives, trade-offs, upgrade path, and how to explain it in an interview. Budget-driven compromises also record the original approach and estimated savings.

## ADR-001: PostgreSQL as system of record; Neo4j and Redis deferred

- **Status:** accepted (2026-12-19). Neo4j was tested in Phase 4 and not adopted (ADR-017).
- **Original approach:** Neo4j + Qdrant + PostgreSQL + Redis from the start.
- **Decision:** PostgreSQL holds documents, clause versions, validity intervals, relation edges and logs. Qdrant holds vectors. Amendment chains are recursive CTEs over an edges table. Redis only if a measured latency or cost need appears.
- **Why:** the corpus is a few thousand clause versions and edges; four stores mean dual writes that can disagree and ~1.5 GB extra RAM on a 16 GB laptop that already runs low.
- **Savings:** $0 direct (all local), but avoids RAM pressure and sync bugs; avoids a paid always-on VM sized for four databases.
- **Trade-offs:** multi-hop path queries are more verbose in SQL than Cypher; no graph visualisation tooling out of the box.
- **Production alternative:** a dedicated graph store (Neo4j) as a read model rebuilt from Postgres, plus Redis for hot query caching.
- **Upgrade path:** Phase 4 compares SQL CTE vs Cypher on resolution correctness, latency and code complexity; Neo4j is added as a rebuildable read model if it wins.
- **Interview answer:** "The graph is a capability, not a database. At our scale Postgres recursive CTEs resolve amendment chains correctly with one source of truth; I measured whether Neo4j improved anything before adding a second store."

## ADR-002: First corpus is RBI KYC for NBFCs

- **Status:** accepted (2026-12-19).
- **Decision:** one domain end to end: KYC Master Direction 2016, its amendment circulars, the 28 Nov 2025 NBFC KYC Directions and later amendments, plus directly cross-referenced directions. SEBI only after RBI passes its gates.
- **Why:** dense amendment history, partial amendments, varied effective dates, and the Nov 2025 consolidation as a natural temporal trap. Small enough to verify by hand.
- **Trade-off:** results may not generalise to other domains; stated explicitly in the README.
- **Interview answer:** "I reduced scale, not depth: one domain with every hard temporal case beats thousands of documents I can't verify."

## ADR-003: Native Windows + PowerShell instead of WSL2

- **Status:** accepted (2026-12-19), at Prince's preference.
- **Decision:** develop in PowerShell on Windows 11 with Docker Desktop; repo at `C:\dev\circular-trail` (outside OneDrive); `.gitattributes` forces LF; CI on Linux is the portability check.
- **Trade-offs:** less Linux practice now; path and line-ending differences possible; no Makefile (use `uv run` commands).
- **Upgrade path:** deployment phase uses a Linux host; Linux skills are picked up there.
- **Interview answer:** "Developer comfort on Windows, with Linux CI as the contract that the code is portable."

## ADR-004: No local LLM; Gemini free tier for development

- **Status:** accepted (2026-12-19).
- **Original approach:** optionally run an LLM locally (Ollama).
- **Decision:** no local LLM (Iris Xe GPU, 16 GB RAM). Gemini Flash-Lite free tier during development behind a provider-agnostic client with caching; paid tier only for final reported runs, with explicit approval. `CT_ALLOW_PAID_LLM_CALLS=false` and `CT_MAX_USD_PER_RUN=0` by default.
- **Trade-offs:** free-tier content may be used by Google to improve products (acceptable for public circulars, not for private data); rate limits are not published and can change.
- **Interview answer:** "Hardware ruled out local generation, so I made the LLM swappable, cached every response, and enforced a dollar cap in config."

## ADR-005: HTML-first ingestion for RBI

- **Status:** accepted for the file format (HTML first, PDF fallback); how files are collected is decided in ADR-006 (2026-12-20).
- **Decision:** parse RBI notification HTML pages as the primary source; PDFs only as fallback. No automated download until RBI's access rules are confirmed.
- **Access check:** on 2026-12-20 a script on Prince's machine requested `https://www.rbi.org.in/robots.txt` and got HTTP 418 with an "Unauthorised Access" page. The crawl rules are therefore unknown, and automated access is not confirmed as permitted. Opening the same URL in Prince's normal browser also showed "You are not authorized to view this page". Other pages were not tested by script from that machine.
- **Why:** the PDF host returned a bot-check page to automated fetches; HTML keeps paragraph structure and footnote links, which parse more reliably than PDF layout.
- **Trade-off:** some annexes and tables exist only as PDFs and may need manual download.
- **Fallback:** save the small corpus by hand in a normal browser and parse the saved HTML files. The block is not to be bypassed (no disguising the script as a browser).
- **Interview answer:** "I choose a source only after confirming its access rules. RBI's site refused my script, so I did not work around the block; because the corpus is small, manual download is the fallback. HTML is my preferred format because it keeps paragraph structure and footnote links."

## ADR-006: Manual collection of RBI documents with a hash manifest

- **Status:** accepted (2026-12-20).
- **Original approach:** a polite scraper with scheduled ingestion.
- **Decision:** Prince saves RBI pages in a normal browser (Save as "Webpage, HTML only") into `data/raw/rbi/`. That folder is git-ignored, so RBI files are not redistributed. A committed manifest, `corpus/manifest.csv`, records `doc_key`, `source_url`, `saved_as`, `retrieved_on`, `sha256` and `notes` for each file. Ingestion reads local files only and is idempotent on `sha256`. "Scheduled ingestion" becomes "ingest new files dropped into the folder".
- **Why:** `https://www.rbi.org.in/robots.txt` returned HTTP 418 to a script and "not authorized" in a browser, so no crawl rules could be read. The corpus is small (estimated 40 to 120 pages).
- **Trade-offs:** manual effort; no automatic alerts when RBI changes a page; human error when saving (mitigated by hash and parse checks).
- **Production alternative:** a licensed data feed or written permission from RBI.
- **Interview answer:** "When the source refused automated access and published no rules, I didn't work around it; I collected a small corpus by hand and made it reproducible with a hashed manifest."

## ADR-007: Search over one clause plus its parents' text

- **Status:** accepted (2026-12-22). Its effect on retrieval quality is not measured yet; the Phase 2 evaluation will compare it with bare clause text.
- **Context:** the store holds one row per clause, but many clauses only make sense under their parent. Clause 31(a) of the 2016 Direction says "Registration certificate"; "partnership firm" appears only in clause 31. 64 of its 686 clauses are under 40 characters.
- **Decision:** the unit of retrieval stays one clause, so citations stay exact. The text we index for it is its parents' text, outermost first, then its own. All of it must come from the same date.
- **Alternatives:** the clause alone (loses the subject); fixed-size chunks (cut across clauses, so citations and validity dates blur); one text per top-level paragraph (imprecise citations, and a change to one sub-clause changes the whole text); an LLM-written context sentence per clause (costs money, not reproducible, can invent facts).
- **Trade-offs:** parent words repeat in every child, so siblings look more alike; texts get longer. A clause's searchable text also changes when only its parent is amended, which the indexing step must handle.
- **Upgrade path:** cap or drop far parents if evaluation shows that siblings crowd the results.
- **Interview answer:** "I index small and cite small, but embed with context: each clause carries its parents' wording from the same date, because legal sub-clauses are often sentence fragments."

## ADR-008: One index with both vectors, filtered by date before ranking

- **Status:** accepted (2026-12-22).
- **Context:** a question has a date, and a clause has several wordings over time. Keyword search is strong on exact terms, dense search on meaning.
- **Decision:** one Qdrant point per search unit, holding a dense vector, a BM25 sparse vector and the validity period as two integers. Both searches run with the filter `valid_from <= as_of < valid_to`, and their lists are merged with Reciprocal Rank Fusion (k = 60) in our own code. A repealed direction's units end on the day its replacement was issued (`replaces` in `corpus/documents.csv`; paragraph 73 of the 2025 NBFC Direction states the repeal).
- **Alternatives:** filter after searching (the top results can all be outdated, leaving few or none); put the date in the query text (embeddings do not do date arithmetic); a separate BM25 library (a second index to keep in sync, with its own filter); adding the raw scores with weights (BM25 and cosine are on different scales, and the weight needs tuning data); Qdrant's built-in fusion (fine, but ours is ten visible, tested lines).
- **Trade-offs:** BM25's idf counts all periods together, so a word's rarity is slightly off for any one date. The repeal rule assumes the corpus serves NBFCs: for a bank, the 2016 Direction was not replaced by the NBFC one.
- **Upgrade path:** a reranker over the top 50 (Phase 5); an entity-type filter if banks are added.
- **Interview answer:** "The date is a hard constraint, not a relevance signal, so I filter on it before ranking. Similarity then only has to choose among clauses that were actually law on that day."

## ADR-009: Local bge-small through fastembed; results as files, not MLflow

- **Status:** accepted (2026-12-22).
- **Original approach:** sentence-transformers with PyTorch, and MLflow for run tracking.
- **Decision:** `BAAI/bge-small-en-v1.5` run by fastembed on ONNX Runtime. Each evaluation writes `report.md` and `scores.json` (with its settings and a hash of the question file) to `evaluation/results/`, versioned in git.
- **Why:** no PyTorch install on a laptop with little free disk and RAM, and $0 cost. There are a handful of runs so far, and git already records which code produced which numbers.
- **Alternatives:** API embeddings (cost, and the index would depend on a vendor); bge-base (larger and slower; worth a later comparison); MLflow now (a large dependency for a few runs).
- **Trade-offs:** texts beyond 512 tokens are cut for dense search. BM25 still sees all of the text.
- **Upgrade path:** Phase 5 fine-tunes on Kaggle/Colab, exports to ONNX and plugs in through the `Embedder` protocol. MLflow comes in then, when there are many training runs to compare.
- **Interview answer:** "I picked the smallest thing that answers the question: a 384-dimension CPU model behind an interface, so a fine-tuned one can replace it and be measured on the same questions."

## ADR-010: The model sits behind one method, with a budget and saved replies

- **Status:** accepted (2026-12-25).
- **Decision:** the pipeline knows only `LLM.ask(system, prompt, schema)`. `GeminiLLM` implements it with Google's Interactions API; `CachedLLM` wraps any model and saves replies on disk; `Budget` refuses a call before it is sent if its worst case could pass a limit.
- **Why the Interactions API:** Google recommends it for new projects and calls the older `generateContent` legacy (checked 2026-12-25).
- **Why save replies:** repeated evaluations cost nothing and give the same result. Gemini 3.5 ignores `temperature`, so repeatability cannot come from the model.
- **Alternatives:** LangChain's model classes (more layers than one method needs); the provider's own caching (cheaper input, but answers still vary); checking the cost after each call (too late to prevent it).
- **Trade-offs:** a saved reply hides a change on the provider's side until the folder `data/llm_cache` is cleared. The error class comes from a private module of the library; a test guards it. The code cannot see whether a key has billing, so "free" depends on using a key without it, and the number of calls is limited as well.
- **Upgrade path:** another provider is one new class, compared on the same questions.
- **Interview answer:** "I check the worst-case cost before the call, not the real cost after it, and I count failed replies too, because they are billed."

## ADR-011: Fixed rules read the date; the model only adds search terms

- **Status:** accepted (2026-12-25). The effect of the added terms is not measured yet.
- **Decision:** `read_date` finds the day with regular expressions and takes the last day of a period. If the wording does not name one day, the user is asked. The model lists formal terms, which are added to the question for searching, and reports words about time as a safety net.
- **Alternatives:** the model reads the date (flexible, but a wrong date gives a perfect-looking answer from the wrong law); always today (wrong for historical questions); the model rewrites the whole question (can lose what the user asked).
- **Trade-offs:** some wordings are not understood ("two years ago") and lead to a question back. "In 2023" becomes 31 December, even if the rule changed during the year; the answer always shows the date used.
- **Upgrade path:** report a change inside the period; compare two dates.
- **Interview answer:** "The date decides which law applies, so I read it with testable rules and ask when they can't decide. The model does what it is good at, which is knowing that video KYC is called V-CIP."

## ADR-012: Every claim needs an exact quote, checked by code

- **Status:** accepted (2026-12-25).
- **Decision:** the model returns claims, each with one source and the words that prove it. Code checks that the source exists, was in force, contains the quote, and holds every number of the claim. Failing claims are removed. No claim left after two attempts means a refusal.
- **Alternatives:** trust the citations (models cite real clauses for invented rules); ask the model for its confidence (poorly calibrated); a second model as judge (costs a call per claim, and can be wrong too; planned for Phase 6 on top of this).
- **Trade-offs:** a true quote used for a wrong claim passes. A correct claim is lost if the model shortens the quote or calculates a number (seen in the first runs, question D001).
- **Upgrade path:** an entailment model in Phase 6.
- **Interview answer:** "The model proposes, code disposes. A quote is cheap to check and hard to fake."

## ADR-013: LangGraph for the flow, plain functions for the steps

- **Status:** accepted (2026-12-25).
- **Decision:** a LangGraph `StateGraph` with five nodes, one loop (at most one retry) and two early exits. Nodes and edges are plain functions of the state; no LangChain model or retriever classes are used.
- **Alternatives:** plain Python (enough for five steps, but the paths are harder to see, and streaming would be written by hand); an agent that chooses its own steps (harder to test and to limit in cost).
- **Trade-offs:** one more dependency, whose types mypy cannot fully check (one ignore in `_build`).
- **Interview answer:** "It is a fixed workflow, not an agent. In compliance I want to know every path the system can take."

## ADR-014: Judge answers by key facts first

- **Status:** accepted (2026-12-25). First runs made on 2026-12-25 (E002). The dev labels were checked on 2026-12-27, the test labels are drafts.
- **Decision:** each question lists the facts that a right answer must hold and, for changed rules, the outdated values that it must not. Dev (124 questions; 125 until U006 was removed) is for improving; test (150) shares no clause with dev and runs once, after a person has checked it. `no-date` is the baseline: ordinary RAG.
- **Alternatives:** a model as judge from the start (costs quota, and needs checking against a person first); similarity to a sample answer (rewards wording, and "10%" and "25%" look almost the same).
- **Trade-offs:** facts are matched as words, so a sentence that denies the fact still counts.
- **Upgrade path:** a judge model in Phase 6, compared with human labels.
- **Interview answer:** "For regulation, one wrong number makes the answer wrong, so I score the numbers, not the style."

## ADR-015: References between clauses come from fixed patterns, and carry dates

- **Status:** accepted (2026-12-25).
- **Decision:** `find_references` turns "clauses (5) and (6)" or "sub-clause (x) of clause (1) of paragraph 5" into clause paths. Each link is a `REFERS_TO` row whose `effective_on` is the first day of the wording that makes it. Links from replaced wordings get confidence 0.5 and are not used in search. Labels that match no clause are printed, not guessed.
- **Alternatives:** a language model reads the references (copes with odd wordings, but costs calls and its mistakes are hard to see); links without dates (would connect a 2018 clause through a 2024 wording).
- **Trade-offs:** "Section 46" in old wordings is skipped, because "Section" nearly always means an Act. What the patterns miss has not been measured.
- **Upgrade path:** a labelled sample to measure recall; a model for the unresolved labels only.
- **Interview answer:** "Legal text is regular, so patterns are enough, and every link can be traced to the words that made it."

## ADR-016: Linked clauses join the search as a third ranked list

- **Status:** accepted (2026-12-25), on draft labels (E003).
- **Decision:** the clauses that the 3 best hits point to are fused with the BM25 and dense lists by RRF. The number of results does not change. Links are copied into the Qdrant points, so search needs no database query.
- **Alternatives:** add linked clauses on top of the results (more text for the model on every question); add children or whole clause families (worse on the dev questions); a reranker (Phase 5).
- **Trade-offs:** no measurable change on general questions; it helps questions that need two linked clauses. Changing links means rebuilding the index.
- **Later (29 December, E015):** "costs nothing" is no longer right. After the reranker, links lower nDCG@10 on general questions by about 0.03 (test and dev). Recall@16 stays the same. On 20 questions written to need links they add +0.267 (+0.145 to +0.347; labels checked by Prince the same day). That supports the decision but is a small set made for the purpose. How often real questions need links is unknown. The decision stays.
- **Interview answer:** "On general questions it gives no gain and costs a little in the order. It was built for questions that need a second clause, and there it helped a lot, on a small set of 20 that I checked. I report both."

## ADR-017: PostgreSQL stays the graph store

- **Status:** accepted (2026-12-25). Answers the open question of ADR-001.
- **Decision:** no Neo4j. Recursive SQL follows the links.
- **Evidence (E004):** equal answers for all 4,762 inputs of three question types. PostgreSQL was faster on each (medians 1.0 to 1.6 ms against 1.5 to 13.7 ms) and needs no second service (Neo4j used about 620 MB).
- **Alternatives:** Neo4j as a read copy (shorter queries, a viewer for exploring, but a second store to keep in step); NetworkX in memory (simple, but reloads everything and has no dates).
- **Trade-offs:** a recursive query is about 20 lines where Cypher needs a few.
- **Upgrade path:** Neo4j as a rebuildable read copy, if paths become long or the links grow to millions. This test does not show who is faster then.
- **Interview answer:** "The graph is in the data, not in the product name. I measured both on my own questions."

## ADR-018: Comparisons and trails are computed, not generated

- **Status:** accepted (2026-12-25).
- **Decision:** "What changed?" is answered with a word-by-word difference of two stored wordings, and "who changed it?" with the stored amendment links. No language model is called. If a counterpart across the 2025 replacement is not known, the result says `unknown`; it never says "added".
- **Alternatives:** give both texts to the model and ask for a summary (easier to read, but it can leave out a change).
- **Trade-offs:** small edits such as "RE" to "NBFC" are shown too, so the output is longer than a summary.
- **Upgrade path:** a model summary shown next to the computed difference, checked like any other claim.
- **Interview answer:** "If a fact can be computed, I don't generate it."

## ADR-019: A small classifier chooses the route; no classifier refuses

- **Status:** accepted (2026-12-25), on draft labels (E005, E006).
- **Decision:** TF-IDF + logistic regression sorts questions into rule, compare, history and other. It is trained at start-up from `intent_dev_v1.csv`; no model file is saved. A comparison also needs two dates, a trail needs a probability of 50%. The answerability classifier is measured but not used.
- **Alternatives:** keywords only (as good for "compare", blind to "other"); the language model (more accurate in E005, 0.984 against 0.788 macro F1, but about 1.4 seconds and one more call per question); a saved model file (tied to one library version, and loading it runs code).
- **Trade-offs:** we accept a less accurate classifier. A missed comparison takes the normal route and gets a normal answer, not a comparison. The 189 examples were written by the assistant, not by users.
- **Upgrade path:** let the existing search-terms call name the kind as well (proposed, not built); label real questions from the query log.
- **Interview answer:** "A wrong route must do little harm, so the classifier proposes and simple conditions decide."

## ADR-020: A small local reranker, before links are followed

- **Status:** accepted (2026-12-25), on draft labels (E008).
- **Decision:** `ms-marco-MiniLM-L-6-v2` through fastembed gives the best 20 hits a new order. Links are then followed from its best 3, and both lists are fused. The reranker compares with the user's question, not with the added search terms.
- **Alternatives:** `bge-reranker-base` (about 1 GB, slower on a CPU; not measured); a reranking API (cost, and questions leave the machine); reranking after the links (pushed linked clauses down, C5.3); no reranker.
- **Trade-offs:** about 0.8 s more per question on the laptop, a gain that is not clear on either question set alone, and one more model of about 80 MB to download once.
- **Upgrade path:** a fine-tuned version behind the same `Reranker` protocol.
- **Later (29 December, E015):** the reranker's gain is positive on test and dev, but not confirmed on test (+0.049, -0.012 to +0.108). It does not change how often a right clause is among the 16 sources on test. The decision stays; the question is open.
- **Interview answer:** "A fast model finds, a careful model sorts. And a clause that came in through a link is not judged by its looks."

## ADR-021: Hold out whole topics, with five folds

- **Status:** accepted (2026-12-25).
- **Decision:** a topic is a paragraph with all sub-clauses, versions, linked copies and equal wordings. Each evaluation question is scored by a model that never saw its topic, neither as a right nor as a wrong clause.
- **Alternatives:** a random split (leaks near-copies); a split by document (we have two, and one replaced the other); one fixed held-out part (the topics of all evaluation questions cover most of the clauses, so little would be left for training).
- **Trade-offs:** five times the training, and uneven folds (48, 18, 18, 18, 18).
- **Interview answer:** "The test must be on topics that the model has never seen, in any version."

## ADR-022: Train on a free GPU and bring back only scores

- **Status:** accepted (2026-12-25). Rehearsed with tiny models; the real run is pending.
- **Decision:** the project exports plain files, a Colab notebook trains, and one small file of scores comes back. The training packages are not dependencies of the project.
- **Alternatives:** training on a CPU (roughly 10 hours); a paid GPU (budget); copying 15 models back (about 1.5 GB).
- **Trade-offs:** one manual step in the browser. A chosen model must be exported separately.
- **Interview answer:** "Labels never leave the project: the notebook only produces scores, and I evaluate them with the application's own search code."

## ADR-023: A small local model that looks for contradictions

- **Status:** accepted (2026-12-25), on draft labels (E009).
- **Decision:** `nli-deberta-v3-xsmall` (87 MB, CPU) reads the clause's own words and the claim. A claim is doubtful if the chance of a contradiction is above 0.5.
- **Alternatives:** demanding proof (fails for list items, C6.1); the larger models (no clear gain, two to three times the size); a language model for every answer (one more call; measured in E011, see the note in ADR-024); word overlap (as good as guessing).
- **Trade-offs:** about half of the wrong test claims get no warning, and the reason is always the same sentence.
- **Upgrade path:** `JudgeVerifier` with this model as its first reader.
- **Interview answer:** "The question decides the quality: 'does the clause rule this out?' worked, 'does it prove this?' did not."

## ADR-024: Warn about doubtful claims, do not remove them

- **Status:** accepted (2026-12-25).
- **Decision:** the exact checks of Phase 3 still remove claims. The model of Phase 6 only adds "Please check this one".
- **Alternatives:** removing them (at 2% wrong claims, about four of ten removed claims would be right); a lower limit (finds more, but four of five warnings would be wrong); no check.
- **Trade-offs:** the user has to read the clause for a doubtful claim. An error without a warning looks safe.
- **Interview answer:** "A certain check may delete. An uncertain one may only warn."
- **Note, 2026-12-27, the judge stays off:** on draft labels Gemini as judge found 99% of the wrong claims with 1.3% false alarms (E011). It is still not switched on. It needs one more call for each answer on a limit of 500 a day, there are only 2 real mistakes as evidence (it found 1), and most answers that are not right have problems a check of single claims cannot see (E012). To reverse this: check the labels, collect more real mistakes, then use `JudgeVerifier`.

## ADR-025: One Python server sends the API and a prebuilt web page

- **Status:** accepted (2026-12-25).
- **Decision:** FastAPI serves the API. Next.js builds plain files (`output: "export"`) and the same server sends them. While an answer is made, only the finished *steps* are streamed (server-sent events). The answer comes at the end, in one piece.
- **Why:** claims are checked after they are written. A sentence that is streamed word by word is on the screen before the check can remove it. One server needs little memory, and no CORS rules, because page and API share one address.
- **Alternatives:** a second Node server (more memory, a second thing to start); WebSockets (two-way, which we do not need); streaming the words (unchecked text); Streamlit (faster to build, less control).
- **Trade-offs:** the user waits longer for the first sentence. No server-side rendering. The roadmap named shadcn/ui; plain Tailwind was enough for three pages.
- **Interview answer:** "I stream progress and not text, because in a compliance tool nothing unchecked should ever be visible."

## ADR-026: Traces in a local file, no tracing service

- **Status:** accepted (2026-12-25). Replaces the roadmap idea of Langfuse.
- **Decision:** every question adds one JSON line with the time, tokens and cost of each step to `data/query_log.jsonl` (git-ignored). The quality page shows P50 and P95 from it.
- **Why:** questions can hold sensitive details and stay on the machine. There is one user and one process.
- **Alternatives:** Langfuse in the cloud (questions leave the machine, one more account); Langfuse on the laptop (several more containers for a laptop short of memory); OpenTelemetry (made for many services).
- **Trade-offs:** no search or charts over traces, and the file grows without a limit.
- **Interview answer:** "I log the same fields a tracing tool would, so changing later means writing one function again."

## ADR-027: Keep the ready-made search models

- **Status:** accepted (2026-12-27), from E013.
- **Decision:** the fine-tuned embedding model and reranker are not used. The date filter stays a hard rule in the database.
- **Why:** on the 100 checked questions the tuned reranker is not better (-0.018, interval -0.051 to +0.016). Using it would mean one more training run on all topics, an export, a place to store it, and our own model to look after.
- **Alternatives:** the tuned reranker (clearly better on 20 link questions; their labels were checked on 29 December and none changed); a reranker that reads dates instead of a filter (13% outdated first hits against 0%).
- **Trade-offs:** we give up a likely gain on questions that need cross-references.
- **To reverse this:** more checked link questions that confirm the gain, then train once on all topics (`--fold -2`) and export to ONNX.
- **Interview answer:** "I fine-tuned 15 models with topic-held-out folds, and the ready-made reranker was as good on my checked questions. So I shipped the simpler one."

## ADR-028: Where to run the app

- **Status:** replaced by ADR-030 on 29 December 2026. Before that, option C was chosen by Prince (27 December 2026), with a login so that only Prince can use it.

**Needs:** PostgreSQL, Qdrant, about 250 MB of local models on the CPU, a secret Gemini key and server-sent events for live progress. There is no login in the app. Anyone who can open it can use up the free daily limit of Gemini.

| Option | Cost | For it | Against it |
|---|---|---|---|
| A. Laptop only, plus a recorded demo (first suggestion) | $0 | Nothing to secure. The video always works | No live link to send |
| B. Laptop plus a Cloudflare quick tunnel during a meeting | $0 | `--allowed-mail` lets in only named email addresses, with a one-time PIN | Quick tunnels do not support server-sent events, so the page must first get a mode without live progress. The laptop must be on |
| **C. Oracle Always Free server** (chosen) | $0, but needs a cloud account | Always online. 2 ARM cores and 12 GB of memory should be enough | Our stack has not run on ARM yet, but every library and image has an ARM build. Oracle may take back idle servers. Sign-up needs a phone number and a credit card. The server must be kept updated |
| E. Laptop plus Tailscale Funnel | $0 (beta) | A fixed public HTTPS address, no credit card, and our login guards it | Needs a Tailscale account. Works only while the laptop is on. Its page does not mention server-sent events, so they must be tried |
| D. Hugging Face Docker Space | Needs a paid plan | Simple to publish | Docker Spaces are no longer free. The disk is not permanent |

Checked on 27 December 2026 in the official pages: [Cloudflare quick tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/), [protected quick tunnels](https://developers.cloudflare.com/changelog/post/2026-10-02-protected-quick-tunnels/), [Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm), [Hugging Face Spaces](https://huggingface.co/docs/hub/en/spaces-overview). None of the options was tried.

[Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) was added later the same day.

**Before B, C, D or E:** a login, and a check that the server never opens to others without it (both done, ADR-029). With one user, a daily limit per person is not needed.

## ADR-029: One password in front of everything

- **Status:** accepted (2026-12-27).
- **Decision:** a small ASGI class lets nothing through without a session: no page, no API, no list of endpoints. There is one password, stored only as a salted scrypt hash. A right password starts a session of 7 days: a random token in a cookie (`HttpOnly`, `SameSite=Lax`, `Secure` behind HTTPS). The server keeps only the hash of the token, in memory. Five attempts per visitor in 15 minutes. Without a password the server refuses to listen to other computers, and also refuses to start when `CT_API_HOSTS` holds another name (a tunnel).
- **Why:** there is one user. Every open door would let strangers use up the free daily limit of Gemini.
- **Alternatives:** HTTP basic auth in Caddy (three lines, but no logout and no limit on guessing); accounts in the database (for more users); login with Google (one more service); a signed token such as JWT (cannot be ended on the server without a list, which is the list we have now).
- **Trade-offs:** a restart logs you out. The list of attempts is per visitor, so many computers could guess together. A long password makes that hopeless: at least 12 characters are required.
- **Interview answer:** "Deny by default. The wall stands in front of the whole app, so a new endpoint is protected without anybody remembering it."

## ADR-030: Cloud Run and Neon, with the search index inside the image

- **Status:** chosen by Prince (29 December 2026). Replaces option C of ADR-028. The code is written and tested on the laptop; ⏳ it has not run on Google yet.
- **Decision:** one container on Google Cloud Run (Singapore, 1 CPU, 2 GB, at most one copy, none while idle). PostgreSQL is on Neon's free plan. The models and the search index are built into the image. The index is a folder that `qdrant-client` reads into memory, so there is no Qdrant server.
- **Why:** there is one user and few visits, so a server that runs all day is wasted. The index has 1,517 points and changes only with a new version of the corpus. The three local models needed about 800 MB at their peak on the laptop, more than the 512 MB of the free hosts we found.
- **Check:** 360 searches (120 questions, by words, by meaning, and combined with links) gave the same clauses in the same order as the Qdrant server. The folder is slower, 0.30 against 0.08 seconds per search on the laptop, because it compares every point. That is small next to the language model.
- **Alternatives:** Hugging Face Docker Space (now needs a paid plan, $9 a month); Render free (512 MB, so without reranker and claim warnings); an Oracle server (free, but we would have to look after it, and Prince did not want it); vectors in Neon with pgvector (one database less to think about, but BM25 would have to be rebuilt and measured again); Qdrant Cloud (one more account and one more network call).
- **Trade-offs:** the first visit after a break is slow. A stopped container forgets logins, saved model replies and the speed log. The account needs a payment method, and use above the free allowance is charged. A new index needs a new image.
- **Security:** Google's proxy adds the visitor's address at the end of `X-Forwarded-For`; what stands before it can be made up. The limit on guessing therefore reads only the last address (`api/visitor.py`). ⚠ We did not find this order in Google's documents, so step 5 of `docs/DEPLOYMENT.md` tests it. The app runs under its own account, which may read three secrets and nothing else.
- **Interview answer:** "My traffic is one person now and then, so I scale to zero. The index is small and read-only, so I ship it inside the image instead of running a vector database."
