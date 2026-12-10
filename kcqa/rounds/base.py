"""QA 차수 공통 구조: 골든셋 문서, 판정 행, 티켓, 차수."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

Check = Tuple[str, dict]
OTHER = "기타"  # 옵션 티켓이 하나도 없는 행을 묶는 "기타 확인" 옵션의 티켓 id


@dataclass(frozen=True)
class Doc:
    key: str
    vendor: str
    title: str
    drive_id: str

    @property
    def drive_url(self) -> str:
        """골든셋 PDF의 Drive 링크. drive_id를 비우면 빈 칸."""
        return f"https://drive.google.com/file/d/{self.drive_id}/view?usp=drive_link" if self.drive_id else ""


@dataclass
class Row:
    doc_key: str
    pages: str
    tickets: str
    kind: str
    expected: str
    checks: List[Check] = field(default_factory=list)
    check_tickets: List[str] = field(default_factory=list)  # check_tickets[i] = checks[i]의 티켓

    @property
    def key(self) -> str:
        """누적 결과 키. 행 순서가 바뀌어도 내용이 같으면 같은 키."""
        s = f"{self.doc_key}|{self.pages}|{self.tickets}|{self.kind}|{self.expected}"
        return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class Ticket:
    id: str  # 옵션 키·시트 탭 이름
    vendor: str  # 대상 문서
    desc: str  # 확인 내용
    scope: str = ""  # 범위 (화면에서 묶어 보여 줌)
    tickets: str = ""  # 화면에 보여 줄 티켓. 비우면 id

    @property
    def label(self) -> str:
        return self.tickets or self.id


def H(page=None, clause=None, text=None, level=None, title=None) -> Check:
    p = {"page": page}
    if clause is not None:
        p["clause"] = clause
    if text is not None:
        p["text"] = text
    if title is not None:
        p["title"] = title
    if level is not None:
        p["level"] = level
    return ("heading", p)


def ticket_sort_key(t: "Ticket"):
    """범위 가나다 순(한글 먼저) > 티켓 오름차 순."""
    sc = t.scope or ""
    return (0 if sc[:1] and "가" <= sc[0] <= "힣" else 1, sc, t.id)


def assign_check_tickets(row: Row, option_ids: List[str], by_check: Dict[str, str]) -> List[str]:
    """행의 확인마다 티켓을 정한다 (스펙 5.1).

    - 행 티켓이 하나: 모든 확인이 그 티켓 (옵션 목록에 없으면 기타)
    - 여럿: 확인 종류 지정(by_check)이 행 티켓에 있으면 그것, 아니면 행 티켓 중 round.py TICKETS 순서로 앞선 티켓, 없으면 기타
    """
    ts = [t.strip() for t in row.tickets.split(",") if t.strip()]
    opts = [t for t in option_ids if t in ts]
    if len(ts) == 1:
        one = ts[0] if ts[0] in option_ids else OTHER
        return [one for _ in row.checks]
    out = []
    for name, _ in row.checks:
        t = by_check.get(name)
        if t in ts and t in option_ids:
            out.append(t)
        else:
            out.append(opts[0] if opts else OTHER)
    return out


@dataclass
class Round:
    id: str
    name: str
    file_tag: str
    revised: str
    vendor_note: str
    tickets: List[Ticket]
    docs: Dict[str, Doc]
    rows: List[Row]
    match_doc: Callable[[str], Optional[Doc]]

    @classmethod
    def build(cls, id: str, round_mod, docs_mod, rows_mod) -> "Round":
        ids = [t.id for t in round_mod.TICKETS]  # 다중 티켓 행 배정 우선순위 = round.py에 적은 순서
        tickets = sorted(round_mod.TICKETS, key=ticket_sort_key)  # 화면·시트 탭 순서
        for r in rows_mod.ROWS:
            r.check_tickets = assign_check_tickets(r, ids, round_mod.BY_CHECK)
        return cls(id, round_mod.NAME, round_mod.FILE_TAG, round_mod.REVISED, round_mod.VENDOR_NOTE,
                   tickets, docs_mod.DOCS, rows_mod.ROWS, docs_mod.match_doc)

    def ticket_ids(self) -> List[str]:
        return [t.id for t in self.tickets]

    def rows_for(self, doc_key: str) -> List[Row]:
        return [r for r in self.rows if r.doc_key == doc_key]

    def tickets_for_doc(self, doc_key: str) -> List[str]:
        have = {t for r in self.rows_for(doc_key) for t in r.check_tickets}
        return [t for t in self.ticket_ids() if t in have]
