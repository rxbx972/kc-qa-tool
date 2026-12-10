"""검증 옵션 규칙(스펙 5.3) — 파일명만으로 판단. 브라우저도 같은 결과를 이 함수(/plan API)로 받는다."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List

from .rounds.base import Round

NO_FILES = "PDF를 선택하세요"
NO_TICKETS = "선택한 티켓이 없습니다. 옵션을 끄면 산출물만 받습니다"


@dataclass
class OptionPlan:
    docs: List[dict] = field(default_factory=list)  # {"filename", "doc_key", "vendor"}
    applicable: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    tickets: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def plan_option(rnd: Round, filenames: List[str], tickets: List[str]) -> OptionPlan:
    plan = OptionPlan()
    have = set()
    non_golden = []
    for name in filenames:
        doc = rnd.match_doc(Path(name).name)
        plan.docs.append({"filename": name, "doc_key": doc.key if doc else None, "vendor": doc.vendor if doc else None})
        if doc:
            have.update(rnd.tickets_for_doc(doc.key))
        else:
            non_golden.append(name)
    plan.applicable = [t for t in rnd.ticket_ids() if t in have]
    chosen = list(dict.fromkeys(tickets))
    plan.tickets = [t for t in rnd.ticket_ids() if t in chosen]

    if not filenames:
        plan.errors.append(NO_FILES)
    if non_golden:
        plan.errors.append(f"골든셋이 아닌 파일: {', '.join(non_golden)} → 옵션을 끄거나 파일을 빼세요")
    if not chosen:
        plan.errors.append(NO_TICKETS)
    bad = [t for t in chosen if t not in plan.applicable]
    if bad and filenames:
        plan.errors.append(f"올린 파일에 해당 문서 없는 티켓: {', '.join(bad)}")

    sel = set(chosen)
    empty = Counter()
    for d in plan.docs:
        if d["doc_key"] and not sel.intersection(rnd.tickets_for_doc(d["doc_key"])):
            empty[d["vendor"]] += 1
    if sel:
        plan.notes = [f"{v} 파일 {n}개는 선택한 티켓에 해당 판정이 없어 산출물만 받습니다" for v, n in empty.items()]
    return plan
