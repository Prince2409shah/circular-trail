"""Checks for the claim checkers (Phase 6). No model is downloaded or called."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from circulartrail.evaluation.claims import (
    LabelledClaim,
    auc_interval,
    count,
    cross_validate,
    kappa,
    precision_at,
    read_claims,
    threshold,
)
from circulartrail.llm.client import BadReplyError, Reply, Usage
from circulartrail.verify.cli import CLAIMS, IN_APP, missing_words, report, spread
from circulartrail.verify.entailment import Inference, softmax
from circulartrail.verify.judge import PER_CALL, Verdict, Verdicts, judge, prompt
from circulartrail.verify.verifier import Item, JudgeVerifier, LocalVerifier

ROOT = Path(__file__).parents[2]


def _claim(i: int, path: str = "1") -> LabelledClaim:
    return LabelledClaim(
        f"C{i}", "rbi", path, date(2024, 1, 1), "text", "quote", False, "written", "ok", False
    )


class FakeLLM:
    def __init__(self, *items: Verdict) -> None:
        self.items = list(items)

    def ask(self, system: str, prompt: str, schema: type) -> Reply:  # type: ignore[type-arg]
        return Reply(Verdicts(items=self.items), Usage(1, 1), 0.0, 0.0)


def _verdict(claim: int, verdict: str) -> Verdict:
    return Verdict.model_validate({"claim": claim, "reason": "", "verdict": verdict})


def test_counts_look_for_wrong_claims() -> None:
    c = count([True, True, False, False, False], [True, False, True, False, False])
    assert (c.found, c.missed, c.false_alarms, c.passed) == (1, 1, 1, 2)
    assert (c.recall, c.precision) == (0.5, 0.5)
    assert c.false_alarm_rate == pytest.approx(1 / 3)
    assert count([True, False], [False, False]).precision is None  # nothing was flagged


def test_the_limit_keeps_false_alarms_low() -> None:
    wrong = [False] * 100 + [True] * 5
    doubt = [i / 100 for i in range(100)] + [0.99] * 5
    limit = threshold(wrong, doubt)
    assert sum(d > limit for w, d in zip(wrong, doubt, strict=True) if not w) == 5


def test_the_limit_comes_from_other_topics() -> None:
    # All claims of the first topic look doubtful, right or wrong. Their own scores must
    # not raise the limit that they are judged by, so all are flagged.
    wrong = [i % 2 == 0 for i in range(40)]
    doubt = [0.9 if w else 0.1 for w in wrong]
    topics = [f"t{i // 4}" for i in range(40)]
    for i in range(4):
        doubt[i] = 0.95
    assert cross_validate(wrong, doubt, topics)[:4] == [True] * 4


def test_rare_errors_make_removals_unreliable() -> None:
    assert precision_at(0.5, 0.8, 0.05) == pytest.approx(0.94, abs=0.01)
    assert precision_at(0.02, 0.8, 0.05) == pytest.approx(0.25, abs=0.01)
    assert precision_at(0.02, 0.0, 0.0) == 0.0


def test_kappa_is_agreement_beyond_chance() -> None:
    assert kappa([True, False, True, False], [True, False, True, False]) == 1.0
    # 90% agreement, but only because nearly everything is "right".
    assert kappa([True] + [False] * 9, [False] * 10) == 0.0


def test_softmax_adds_up_to_one() -> None:
    assert sum(softmax([1000.0, 0.0, -5.0])) == pytest.approx(1.0)
    assert softmax([2.0, 2.0]) == [0.5, 0.5]


def test_missing_words_ignore_how_numbers_are_written() -> None:
    assert missing_words("records are kept for five years", "records kept 5 years") == 0.0
    assert missing_words("the NBFC shall", "the bank shall") == pytest.approx(1 / 3)


def test_judge_keeps_the_order_of_the_claims() -> None:
    llm = FakeLLM(_verdict(2, "unsupported"), _verdict(1, "supported"))
    verdicts, _ = judge(llm, [("a", "b"), ("c", "d")])
    assert [v and v.verdict for v in verdicts] == ["supported", "unsupported"]


def test_judge_that_contradicts_itself_gives_no_verdict() -> None:
    llm = FakeLLM(_verdict(1, "supported"), _verdict(1, "unsupported"), _verdict(7, "supported"))
    verdicts, _ = judge(llm, [("a", "b"), ("c", "d")])
    assert verdicts == [None, None]


def test_judge_prompt_holds_every_pair() -> None:
    assert prompt([("t1", "c1"), ("t2", "c2")]).count("<claim>") == 2


def test_judge_never_sees_two_claims_on_one_clause() -> None:
    claims = [_claim(i, path=str(i % 5)) for i in range(40)]
    batches = spread(claims)
    assert sum(len(b) for b in batches) == 40
    for b in batches:
        assert len(b) <= PER_CALL
        assert len({c.path for c in b}) == len(b)


def test_the_claim_set_is_well_formed() -> None:
    claims = read_claims(ROOT / CLAIMS)
    assert len({c.id for c in claims}) == len(claims) >= 150
    assert all(
        c.kind not in ("as given", "plain words")
        for c in claims
        if c.origin == "written" and c.wrong
    )
    assert {c.origin for c in claims} == {"gemini", "written"}


def test_unknown_labels_are_refused(tmp_path: Path) -> None:
    f = tmp_path / "c.csv"
    header = "id,instrument_key,path,as_of,claim,quote,label,origin,kind,status,note"
    f.write_text(f"{header}\nC1,rbi,1,2024-01-01,a,b,maybe,written,x,draft,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="maybe"):
        read_claims(f)


class RulesOutWhatIsNew:
    def infer(self, text: str, claims: Sequence[str]) -> list[Inference]:
        return [Inference(0.0, 0.1 if c in text else 0.8) for c in claims]


class BrokenLLM:
    def ask(self, system: str, prompt: str, schema: type) -> Reply:  # type: ignore[type-arg]
        raise BadReplyError("not JSON")


ITEMS = [Item("a b", "x: a b", claim) for claim in "acd"]


def test_local_verifier_doubts_what_the_clause_rules_out() -> None:
    doubts = LocalVerifier(RulesOutWhatIsNew(), limit=0.5).check(ITEMS).doubts
    assert [bool(d) for d in doubts] == [False, True, True]
    assert LocalVerifier(RulesOutWhatIsNew(), limit=0.9).check(ITEMS).doubts == ["", "", ""]


def test_the_judge_reads_only_what_the_first_checker_doubts() -> None:
    llm = FakeLLM(_verdict(1, "supported"), _verdict(2, "unsupported"))
    first = LocalVerifier(RulesOutWhatIsNew(), limit=0.5)
    opinion = JudgeVerifier(llm, first).check(ITEMS)
    assert [bool(d) for d in opinion.doubts] == [False, False, True]
    assert len(opinion.replies) == 1


def test_nothing_to_judge_costs_no_call() -> None:
    first = LocalVerifier(RulesOutWhatIsNew(), limit=0.9)
    assert JudgeVerifier(BrokenLLM(), first).check(ITEMS).doubts == ["", "", ""]


def test_a_failed_check_is_a_doubt_and_not_an_all_clear() -> None:
    opinion = JudgeVerifier(BrokenLLM()).check(ITEMS)
    assert opinion.doubts == ["it could not be checked"] * 3


def test_report_from_saved_scores_with_and_without_a_judge() -> None:
    claims = [replace(_claim(i, str(i)), wrong=i % 2 == 0) for i in range(40)]
    scores = {
        "topic": {c.id: c.path for c in claims},
        "stopped_by_rules": [],
        "milliseconds": {IN_APP: 5},
        "doubt": {IN_APP: {c.id: 0.9 if c.wrong else 0.1 for c in claims}},
    }
    without = report(claims, scores, {})
    assert "DRAFT" in without and "judge" not in without.lower()
    verdicts = {c.id: {"verdict": "supported", "reason": ""} for c in claims}
    lines = report(claims, scores, verdicts).splitlines()
    assert any(x.startswith("| in the app") and "| 1.00 | 1.00 | 0.0% |" in x for x in lines)
    assert any(x.startswith("| judge |") and "| 0.00 | n/a | 0.0% |" in x for x in lines)
    assert any("kappa 0.00" in x for x in lines)


def test_auc_compares_every_wrong_claim_with_every_right_one() -> None:
    wrong, topics = [True, True, False, False] * 5, [f"t{i // 4}" for i in range(20)]
    # Of each four pairs: two won, one tied, one lost.
    auc, low, high = auc_interval(wrong, [0.9, 0.2, 0.2, 0.3] * 5, topics)
    assert auc == pytest.approx(0.625)
    assert low == pytest.approx(0.625) and high == pytest.approx(0.625)  # all topics are alike
