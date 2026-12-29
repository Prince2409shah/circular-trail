"""Version planning (Phase 1.4) and clause matching."""

from datetime import date

from circulartrail.ingestion.mapping import map_clauses
from circulartrail.ingestion.models import ParsedDocument, ParsedFootnote, ParsedProvision
from circulartrail.ingestion.similarity import similarity
from circulartrail.ingestion.versions import old_wording, plan_versions

START = date(2016, 2, 25)
REC_111 = "DOR.AML.REC.111/14.01.001/2023-24 dated April 28, 2023"
REC_44 = "DOR.AML.REC.44/14.01.001/2023-24 dated October 17, 2023"


def prov(
    path: str, text: str, refs: list[str] | None = None, deleted: bool = False
) -> ParsedProvision:
    return ParsedProvision(
        path=path,
        ordinal=1,
        label=path,
        label_source="text",
        text=text,
        footnote_refs=refs or [],
        is_deleted=deleted,
    )


def doc(
    provs: list[ParsedProvision],
    notes: tuple[tuple[str, str], ...] | list[tuple[str, str]] = (),
    key: str = "a",
    as_on: date | None = None,
) -> ParsedDocument:
    for i, p in enumerate(provs, 1):
        provs[i - 1] = p.model_copy(update={"ordinal": i})
    return ParsedDocument(
        doc_key=key,
        source_sha256="0" * 64,
        title="t",
        issued_on=START,
        updated_as_on=as_on,
        provisions=provs,
        footnotes=[ParsedFootnote(number=n, text=t) for n, t in notes],
    )


def test_old_wording_phrases_from_the_kyc_page() -> None:
    assert (
        old_wording(
            "Deleted vide amendment dated April 20, 2018. Deleted portion read as: "
            "\u201cIf an existing customer ...\u201d"
        )
        == "If an existing customer ..."
    )
    assert (
        old_wording(
            "Amended vide G.S.R. 538(E) dated June 1, 2017. Deleted portion of "
            'paragraph 26 is as follows: "and a self-declaration"'
        )
        == "and a self-declaration"
    )
    assert (
        old_wording(
            "Amended vide amendment dated April 20, 2018. Deleted Portion of read as: 'Card'."
        )
        == "Card"
    )
    assert old_wording(f"Amended vide {REC_111}") is None


def test_unchanged_clause_is_in_force_from_the_start() -> None:
    plan = plan_versions(doc([prov("1", "Text one.")]), START)
    [v] = plan.versions
    assert (v.valid_from, v.valid_to, v.basis, v.how) == (START, None, "inferred", "current")


def test_amended_clause_starts_at_its_last_change_and_leaves_a_gap_before() -> None:
    d = doc(
        [prov("5", "New text.", ["1", "2"])],
        [("1", f"Amended vide {REC_111}"), ("2", f"Amended vide {REC_44}")],
    )
    plan = plan_versions(d, START)
    [v] = plan.versions
    assert (v.valid_from, v.valid_to) == (date(2023, 10, 17), None)
    assert plan.gaps["5"] == [(START, date(2023, 4, 28)), (date(2023, 4, 28), date(2023, 10, 17))]


def test_inserted_clause_has_nothing_before_it() -> None:
    d = doc([prov("5A", "Inserted text.", ["1"])], [("1", f"Inserted vide {REC_111}")])
    plan = plan_versions(d, START)
    assert [(v.valid_from, v.valid_to) for v in plan.versions] == [(date(2023, 4, 28), None)]
    assert plan.gaps == {}


def test_deleted_clause_keeps_its_quoted_wording_until_deletion() -> None:
    d = doc(
        [prov("19", "Deleted", ["70"], deleted=True)],
        [("70", "Deleted vide amendment dated April 20, 2018. Deleted portion read as: Old rule.")],
    )
    plan = plan_versions(d, START)
    [v] = plan.versions
    assert (v.text, v.valid_from, v.valid_to, v.how) == (
        "Old rule.",
        START,
        date(2018, 4, 20),
        "footnote 70",
    )


def test_fragment_quote_on_an_amendment_is_not_used_as_the_old_clause() -> None:
    d = doc(
        [prov("26", "Text now.", ["83"])],
        [
            (
                "83",
                "Amended vide Gazette Notification G.S.R. 538(E) dated June 1, 2017. "
                'Deleted portion of paragraph 26 is as follows: "and a declaration"',
            )
        ],
    )
    plan = plan_versions(d, START)
    assert len(plan.versions) == 1 and plan.gaps["26"] == [(START, date(2017, 6, 1))]
    assert any("fragment" in w for w in plan.warnings)


def test_snapshot_fills_a_gap_by_wording_not_by_path() -> None:
    text_2018 = "Every RE shall verify the identity of the customer before opening an account."
    text_now = text_2018[:-1] + ", and record it."
    current = doc([prov("9", text_now, ["1"])], [("1", f"Amended vide {REC_111}")])
    snap = doc(
        [
            prov("7", "Something else entirely about wire transfers and limits."),
            prov("8", text_2018),
        ],
        key="snap",
        as_on=date(2018, 7, 12),
    )
    plan = plan_versions(current, START, [snap])
    old = [v for v in plan.versions if v.how == "snapshot"]
    assert len(old) == 1 and old[0].text == text_2018
    assert (old[0].valid_from, old[0].valid_to) == (START, date(2023, 4, 28))
    assert plan.snapshot_matches == [("9", "8", plan.snapshot_matches[0][2])]
    assert "9" not in plan.gaps


def test_snapshot_does_not_fill_with_an_unrelated_clause() -> None:
    current = doc(
        [prov("9", "Banks shall keep records for five years.", ["1"])],
        [("1", f"Amended vide {REC_111}")],
    )
    snap = doc(
        [prov("9", "Wire transfers above the threshold need originator details.")],
        key="snap",
        as_on=date(2018, 7, 12),
    )
    plan = plan_versions(current, START, [snap])
    assert all(v.how != "snapshot" for v in plan.versions)
    assert "9" in plan.gaps


def test_similarity_ignores_re_vs_nbfc() -> None:
    a = "The RE shall undertake customer due diligence."
    b = "The NBFC shall undertake customer due diligence."
    assert similarity(a, b) == 1.0


def test_mapping_keeps_clear_matches_and_reports_the_rest() -> None:
    old = doc(
        [
            prov(
                "16",
                "Every RE shall carry out periodic updation of KYC of high risk customers "
                "once in two years.",
            ),
            prov(
                "17",
                "Wire transfers shall be accompanied by accurate originator information "
                "at all times.",
            ),
            prov("Chapter", "Chapter II"),
        ],
        key="old",
    )
    new = doc(
        [
            prov(
                "20",
                "Every NBFC shall carry out periodic updation of KYC of high risk customers "
                "once in two years.",
            ),
            prov(
                "21",
                "Cash transactions above ten lakh rupees shall be reported to FIU-IND each month.",
            ),
            prov("22", "Chapter II"),
        ],
        key="new",
    )
    res = map_clauses(new, old)
    assert [(m.new_path, m.old_path) for m in res.matches] == [("20", "16")]
    assert set(res.unmapped) == {"21", "22"}
