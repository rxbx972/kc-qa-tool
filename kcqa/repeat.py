"""같은 문서를 여러 번 파싱했을 때 판정 행별 일관성·결함 발생 빈도.

KC 파싱은 같은 PDF라도 실행마다 결과가 다를 수 있다. 같은 판정 행을 여러 업로드에서 판정했으면
- 일관성: 가장 많이 나온 판정의 비율
- 결함 발생: 결함이 있는 판정(재검증·검증의 Fail, 잔존 확인의 재현)이 나온 횟수
을 낸다. 결함 아님·확인 필요 행은 결함 발생을 세지 않는다("-").
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import List, Tuple

from .analyzer import base_kind, verdict_for
from .rounds.base import Round, Row

DEFECT = {"재검증": "fail", "검증": "fail", "잔존 확인": "pass"}  # 구분별 '결함 있음' 상태
REPEAT_COLS = ["벤더", "문서", "쪽", "티켓", "구분", "기대 결과", "횟수", "판정별", "일관성", "결함 발생", "업로드별 판정"]


@dataclass
class Sample:
    label: str  # 업로드 구분 (분석 시트: 업로드 폴더명, 누적: 실행 ID · 파일명)
    status: str  # pass | fail | review


def _pct(a: int, n: int) -> str:
    return f"{round(100 * a / n)}%"


def repeat_rows(rnd: Round, groups: List[Tuple[str, Row, List[Sample]]]) -> List[dict]:
    """groups: (문서 키, 판정 행, 업로드별 결과). 2회 이상 판정한 행만 돌려준다."""
    out = []
    for doc_key, row, samples in groups:
        n = len(samples)
        if n < 2:
            continue
        verdicts = [verdict_for(row.kind, s.status) for s in samples]
        c = Counter(verdicts)
        top = c.most_common(1)[0][1]
        bad = DEFECT.get(base_kind(row.kind))
        defects = sum(1 for s in samples if s.status == bad)
        doc = rnd.docs[doc_key]
        out.append({
            "vendor": doc.vendor, "doc": doc.title, "pages": row.pages, "tickets": row.tickets, "kind": row.kind,
            "expected": row.expected, "n": n,
            "by_verdict": " · ".join(f"{v} {k}" for v, k in c.items()),
            "consistency": f"{_pct(top, n)} ({top}/{n})",
            "defect": f"{defects}/{n} ({_pct(defects, n)})" if bad else "-",
            "samples": "; ".join(f"{s.label}: {v}" for s, v in zip(samples, verdicts)),
            "consistent": top == n,
        })
    return out


def repeat_cells(r: dict) -> list:
    return [r["vendor"], r["doc"], r["pages"], r["tickets"], r["kind"], r["expected"], r["n"], r["by_verdict"],
            r["consistency"], r["defect"], r["samples"]]
