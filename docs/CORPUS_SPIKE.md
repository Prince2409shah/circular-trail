# Corpus spike: RBI KYC for NBFCs (Phase 0)

Date: 2026-12-20. Goal: decide whether historical versions of the KYC rules can be obtained, and in what format, before writing any ingestion code.

## Verdict

Historical reconstruction is feasible but must be built from **amendment circulars + footnotes**, not from downloaded snapshots. RBI updates directions in place ("Updated as on ..."), so the live page only shows the latest text. Ingestion should be **HTML-first**: the notification HTML pages are fetchable, while the `rbidocs.rbi.org.in` PDF host returned a human-verification (bot check) page to an automated fetch.

**Access caveat:** "fetchable" means the pages could be read through a web fetch tool from the cloud; it does not mean automated access is permitted. On 2026-12-20 a script on Prince's machine requested `https://www.rbi.org.in/robots.txt` and got HTTP 418 "Unauthorised Access", and the same URL showed "not authorized" in a normal browser, so the crawl rules are unknown. There will be no crawler: pages are saved by hand (ADR-006).

## Documents inspected

| Document | Reference / date | What we learned |
| --- | --- | --- |
| [Master Direction - KYC Direction, 2016](https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=11566) | 25 Feb 2016, latest "Updated as on" 14 Aug 2025 | Consolidated text updated in place. Lists update dates from 29 May 2019 onward. The saved page has 165 numbered footnotes with their text; most cite an amending circular and its date. Paragraphs 1 to ~75 with lettered sub-clauses; some paragraphs marked "Deleted". |
| [KYC MD 2016, older consolidated page](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=10292&Mode=0) | "Updated as on" 12 Jul 2018 | A separate page still serves an older consolidated version, so *some* historical snapshots exist under different ids. Needs a systematic search. |
| [RBI (NBFC - KYC) Directions, 2025](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12943&Mode=0) | RBI/DOR/2025-26/361, DOR.AML.REC.No.280/14.01.003/2025-26, 28 Nov 2025 | Post-consolidation entity-wise direction. Comes into effect "on the day they are placed on the official website". Page already shows "Updated as on 29 Dec 2025", i.e. the amendment below is merged in place. Paragraphs run to 76. Chapter XI (paragraphs 73 and 74) holds the repeal and saving text. Annexes I and II are linked as PDFs only. |
| [NBFC KYC Amendment Directions, 2025](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=13236) | RBI/2025-26/160, DOR.AML.REC.364/14.01.003/2025-26, 29 Dec 2025 | Clean AMENDS example: inserts an Explanation into paragraph 63 "after sub-paragraph (9)", immediate effect. The saved consolidated page shows the text after 63(9), as instructed, with a footnote citing the amendment. (An earlier note here said 63(7) and no footnote; that was wrong.) |
| [Press coverage of the consolidation](https://www.business-standard.com/amp/finance/news/rbi-consolidates-regulations-into-244-master-directions-125112801051_1.html) | 28 Nov 2025 | ~9,500 circulars repealed or withdrawn, 244 entity-wise Master Directions; RBI says the regulation itself did not change. |

## Implications for the design

1. **Version reconstruction:** ClauseVersion rows are derived by (a) parsing the latest consolidated text, (b) parsing each amendment circular's "shall be substituted / inserted / deleted" instructions, and (c) replaying them backwards with their effective dates. Older consolidated pages (like id 10292) are used to validate the replay, not as the primary source.
2. **Consolidation event (28 Nov 2025):** the 2016 MD and the 2025 NBFC direction need a clause-equivalence mapping (old paragraph maps to new paragraph, same rule). Supersession without content change.
3. **Footnotes are data:** footnotes linking text to amending circulars are the cheapest source of AMENDS edges. Extract them before using any LLM.
4. **Effective dates vary:** "immediate effect", "from the date placed on the website", and future dates all occur; store the phrase and the parsed date separately.
5. **Silent edits are possible but not observed:** the one amendment checked by hand (29 Dec 2025) is footnoted. Compare versions rather than assume every change is annotated.

## Open items (carry into Phase 1)

- [x] Request `https://www.rbi.org.in/robots.txt` from Prince's machine (it was not reachable from the cloud environment). Result on 2026-12-20: HTTP 418 "Unauthorised Access" to a script.
- [x] Open robots.txt in a normal browser. Result on 2026-12-20: "You are not authorized to view this page".
- [x] Decide between automated and manual download: manual, with a hash manifest (ADR-006).
- [ ] Read the RBI site's terms of use in a normal browser and record anything about reuse.
- [x] Locate the repeal chapter of the 2025 NBFC direction: Chapter XI, paragraphs 73 and 74.
- [ ] Save and read Annexes I and II of the 2025 NBFC direction (PDF only).
- [ ] Extract the footnote list of the 2016 MD properly and count distinct amending circulars. A rough script found 165 footnotes in the current page and 33 in the July 2018 page; circular numbers are written inconsistently and need normalising.
- [ ] Find other surviving "Updated as on" snapshot pages for the 2016 MD.
- [ ] Check whether PDFs open in a normal browser, for annexes that exist only as PDF.

Sources were first read through a web fetch tool on 2026-12-20. The four RBI pages were then saved by hand the same day (`corpus/manifest.csv`) and the notes above corrected against the saved files.
