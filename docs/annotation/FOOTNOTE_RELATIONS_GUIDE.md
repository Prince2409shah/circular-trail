# Labelling guide: footnote relations gold set (v1)

Status: **proposed** (written in Phase 1.3; not yet used for a measurement).

File to fill in: `evaluation/gold/footnote_relations_v1.csv`
Page to read: the saved KYC Master Direction, `data/raw/rbi/md-kyc-2016-current.html`,
opened in a browser.

## Why this exists

The extractor reads footnotes with regular expressions. To say how good it is, we need the
right answers written down by a person who did **not** look at the extractor's output.
That is the gold set. The score is only honest if the labels are independent.

**Do not run `circulartrail.ingestion.cli relations` or read its output before you finish.**

## Which footnotes

The sheet already lists 100 footnote numbers, picked at random (seed 20261220) out of the
page's 165. Label exactly those. Do not add or remove footnotes.

## One row per clause

A footnote can sit on more than one clause. Write **one row per clause** that carries the
footnote's superscript number, repeating the footnote number. Add the extra rows directly
under the first one.

## Columns

| column | what to write | example |
|---|---|---|
| footnote | already filled | `38` |
| target_path | the clause the superscript sits on, written as the parser writes paths: paragraph, then each bracket level | `38(a)(ii)`, `5A`, `Annex I/3` |
| change_kind | `amended`, `inserted` or `deleted`, from the first word of the footnote. `none` if the footnote records no change | `inserted` |
| source_ref | the document that made the change, copied as printed. Copy the reference number if there is one; otherwise the G.S.R. number; otherwise "amendment dated <date>"; otherwise the link's Id | `DOR.AML.REC.111/14.01.001/2023-24` |
| effective_on | the date printed after "dated", as YYYY-MM-DD. Leave empty if there is no date or it is unreadable | `2023-10-17` |
| notes | anything odd: a link that points to a different circular than the text, "consolidated", "shifted", a broken date | `link goes to Id 12042` |

Spelling differences in references do not matter ("REC. 46" and "REC.No.46" are scored as
the same circular). Everything else must be exact.

## Hard cases, decided in advance

1. **Text and link disagree.** Write what the **text** says in `source_ref` and put the
   link's Id in `notes`. The text is the legal citation; the link is a website convenience.
2. **Old wording quoted below the first line.** Ignore it. Only the first line names the
   source.
3. **"Deleted vide amendment dated ..." with no number.** `source_ref` =
   `amendment dated April 20, 2018` (with the date as printed).
4. **Gazette notifications (G.S.R. ...(E)).** `source_ref` = `G.S.R. 538(E)`.
5. **"Consolidated" or "shifted".** Label the clause carrying the superscript, and write
   the word in `notes`. Phase 1.4 deals with the moves.
6. **Superscript on a heading, the Introduction or an Annex title.** Use the path of that
   heading as the parser would (`Introduction`, `Annex III`). If unsure, write your best
   path and add `unsure path` to `notes`.
7. **Unreadable date** (for example "November, 201"). Leave `effective_on` empty and note it.

## How it is scored

    uv run python -m circulartrail.evaluation.relations `
        data/interim/md-kyc-2016-current.json evaluation/gold/footnote_relations_v1.csv

A row counts as correct only if footnote, clause, kind, source and date all match. The
report gives precision, recall and F1 for each kind and overall, and lists every miss.
Rows with an empty `change_kind` are treated as not labelled yet, so you can label in parts.

## Time

About 2 to 3 hours for 100 footnotes. Take a break halfway; tired labelling makes bad gold.
