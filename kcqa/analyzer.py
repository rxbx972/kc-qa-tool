"""기대 결과 행의 확인(check)마다 검사를 돌려 판정을 만든다."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Set

from .checks import CHECKS
from .rounds.base import Round, Row

LABELS = {
    "재검증": {"pass": "Pass", "fail": "Fail", "review": "검토 필요"},
    "검증": {"pass": "Pass", "fail": "Fail", "review": "검토 필요"},
    "잔존 확인": {"pass": "재현", "fail": "재현 안 됨", "review": "검토 필요"},
    "결함 아님": {"pass": "확인됨", "fail": "확인됨", "review": "확인됨"},
    "확인 필요": {"pass": "개발 확인 필요", "fail": "개발 확인 필요", "review": "개발 확인 필요"},
}


@dataclass
class CheckOutcome:
    index: int  # row.checks 안 위치
    name: str
    ticket: str
    status: str
    actual: str
    evidence: List[dict] = field(default_factory=list)
    run_id: str = ""  # 누적에서만: 이 결과를 낸 실행


@dataclass
class RowResult:
    row: Row
    status: str
    verdict: str
    actual: str
    evidence: List[dict] = field(default_factory=list)
    checks: List[CheckOutcome] = field(default_factory=list)


def base_kind(kind: str) -> str:
    """QA 문서 구분 칸(`결함 아님 5`처럼 근거 번호가 붙음)에서 판정 종류만 뗀다."""
    for k in LABELS:
        if kind == k or kind.startswith(k + " "):
            return k
    raise KeyError(kind)


def verdict_for(kind: str, status: str) -> str:
    return LABELS[base_kind(kind)][status]


def _combine_status(st: List[str]) -> str:
    if "fail" in st:
        return "fail"
    if "review" in st:
        return "review"
    return "pass"


def combine(row: Row, outcomes: List[CheckOutcome]) -> RowResult:
    """확인 결과들로 행 판정을 만든다(누적 결과에서 최신 확인들로 다시 계산할 때도 사용)."""
    outs = sorted(outcomes, key=lambda o: o.index)
    status = _combine_status([o.status for o in outs])
    actual = " / ".join(o.actual for o in outs)
    evidence = [dict(e, check=o.name) for o in outs for e in o.evidence]
    return RowResult(row, status, verdict_for(row.kind, status), actual, evidence, outs)


def _ticket(row: Row, i: int) -> str:
    return row.check_tickets[i] if i < len(row.check_tickets) else ""


def analyze_rows(rows: List[Row], refined: dict, tickets: Optional[Set[str]] = None) -> List[RowResult]:
    """tickets가 있으면 그 티켓의 확인만 돌리고, 돌릴 확인이 없는 행은 뺀다."""
    out = []
    for row in rows:
        outcomes = []
        for i, (name, params) in enumerate(row.checks):
            t = _ticket(row, i)
            if tickets is not None and t not in tickets:
                continue
            try:
                r = CHECKS[name](refined, params)
                outcomes.append(CheckOutcome(i, name, t, r.status, r.actual, r.evidence))
            except Exception as e:  # 검사 하나가 깨져도 나머지는 계속
                outcomes.append(CheckOutcome(i, name, t, "review", f"검사 오류({name}): {type(e).__name__}: {e}"))
        if outcomes:
            out.append(combine(row, outcomes))
    return out


def analyze(rnd: Round, doc_key: str, refined: dict, tickets: Optional[Set[str]] = None) -> List[RowResult]:
    return analyze_rows(rnd.rows_for(doc_key), refined, tickets)
