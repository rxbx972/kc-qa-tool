"""분석 시트(xlsx) + 같은 이름 json 작성."""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .analyzer import RowResult
from .repeat import REPEAT_COLS, Sample, repeat_cells, repeat_rows
from .rounds.base import Round
from .rounds.v1_0_0_2 import DOCS

XLSX_PREFIX = "KC_v1.0.0_2차_결과"


def xlsx_name(run_id: str) -> str:
    """예: KC_v1.0.0_2차_결과_20261207-135726-c5b1.xlsx"""
    return f"{XLSX_PREFIX}_{run_id}.xlsx"


_default_xlsx_name = xlsx_name  # write_outputs의 xlsx_name 인자와 이름이 겹쳐서

TICKET_TABS = [
    ("1_EX-201", "EX-201"), ("2_EX-207", "EX-207"), ("3_EX-208", "EX-208"),
    ("4_EX-209", "EX-209"), ("5_EX-211", "EX-211"), ("6_EX-210", "EX-210"),
    ("7_EX-202", "EX-202"),
]
SHEETS = ["요약", "KC테스트결과"] + [t for t, _ in TICKET_TABS] + ["T7_후보"]
MAIN_COLS = ["벤더", "문서", "쪽", "티켓", "구분", "기대 결과", "실제 결과", "판정", "Drive 링크"]
FILL = {
    "Fail": "F8D7DA", "검토 필요": "FFF3CD", "Pass": "D4EDDA",
    "재현": "FFE5B4", "재현 안 됨": "D4EDDA",
}


def _row_cells(doc_key: str, rr: RowResult) -> list:
    d = DOCS[doc_key]
    r = rr.row
    return [d.vendor, d.title, r.pages, r.tickets, r.kind, r.expected, rr.actual, rr.verdict, d.drive_url]


def _style(ws, widths):
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="E9ECEF")
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    ws.freeze_panes = "A2"


def _paint(ws, verdict_col: int):
    for row in ws.iter_rows(min_row=2):
        v = row[verdict_col - 1].value
        if v in FILL:
            row[verdict_col - 1].fill = PatternFill("solid", fgColor=FILL[v])
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")


def write_outputs(run_dir: Path, results: Dict[str, List[RowResult]], unmatched: List[str],
                  failed: Optional[Dict[str, str]] = None, xlsx_name: Optional[str] = None,
                  notes: Optional[Dict[str, str]] = None) -> Path:
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    failed = failed or {}
    order = [k for k in DOCS if k in results]

    # ---- result.json
    data = {
        "documents": {
            k: [{"pages": rr.row.pages, "tickets": rr.row.tickets, "kind": rr.row.kind,
                 "expected": rr.row.expected, "actual": rr.actual, "verdict": rr.verdict,
                 "status": rr.status, "drive_url": DOCS[k].drive_url, "evidence": rr.evidence}
                for rr in results[k]]
            for k in order
        },
        "unmatched": unmatched,
        "failed": failed,
    }
    (run_dir / "result.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- xlsx
    wb = Workbook()
    ws = wb.active
    ws.title = "요약"
    ws.append(["벤더", "문서", "행 수", "Pass", "Fail", "검토 필요", "재현", "재현 안 됨", "기타", "비고"])
    for k in order:
        c = Counter(rr.verdict for rr in results[k])
        known = sum(c[x] for x in ["Pass", "Fail", "검토 필요", "재현", "재현 안 됨"])
        ws.append([DOCS[k].vendor, DOCS[k].title, len(results[k]), c["Pass"], c["Fail"], c["검토 필요"],
                   c["재현"], c["재현 안 됨"], len(results[k]) - known, (notes or {}).get(k, "")])
    for k, err in failed.items():
        title = DOCS[k].title if k in DOCS else k
        vendor = DOCS[k].vendor if k in DOCS else ""
        ws.append([vendor, title, 0, "", "", "", "", "", "", err])
    for name in unmatched:
        ws.append(["", name, 0, "", "", "", "", "", "", "골든셋 아님 (파싱 결과만 저장)"])
    _style(ws, [8, 52, 8, 8, 8, 10, 8, 10, 8, 40])

    ws = wb.create_sheet("KC테스트결과")
    ws.append(MAIN_COLS)
    for k in order:
        for rr in results[k]:
            ws.append(_row_cells(k, rr))
    _style(ws, [8, 40, 12, 22, 10, 60, 60, 12, 30])
    _paint(ws, 8)

    for tab, ticket in TICKET_TABS:
        ws = wb.create_sheet(tab)
        ws.append(MAIN_COLS + ["근거"])
        for k in order:
            for rr in results[k]:
                if ticket in rr.row.tickets:
                    ev = json.dumps(rr.evidence[:30], ensure_ascii=False)
                    ws.append(_row_cells(k, rr) + [ev[:32000]])
        _style(ws, [8, 40, 12, 22, 10, 60, 60, 12, 30, 80])
        _paint(ws, 8)

    ws = wb.create_sheet("T7_후보")
    ws.append(["벤더", "문서", "조항 번호", "쪽", "줄", "chunk_id"])
    seen = set()
    for k in order:
        for rr in results[k]:
            for e in rr.evidence:
                if e.get("kind") != "candidate":
                    continue
                key = (k, e.get("chunk_id"), e.get("line"))
                if key in seen:
                    continue
                seen.add(key)
                ws.append([DOCS[k].vendor, DOCS[k].title, e.get("clause"),
                           ", ".join(str(x) for x in e.get("page") or []), e.get("line"), e.get("chunk_id")])
    _style(ws, [8, 40, 12, 10, 80, 38])

    path = run_dir / (xlsx_name or _default_xlsx_name(run_dir.name))
    wb.save(path)
    return path


# ---------------------------------------------------------------- 차수 시트 (팀 서버)

NOTICE = ("판정은 모두 규칙 함수로 냅니다(LLM 미사용). '검토 필요' 행은 자동 판정이 어려운 항목이니, "
          "실제 결과 칸의 근거를 보고 사람이 판단해 주세요.")
SUMMARY_COLS = ["벤더", "문서", "행 수", "Pass", "Fail", "검토 필요", "재현", "재현 안 됨", "기타", "비고"]
_KNOWN = ["Pass", "Fail", "검토 필요", "재현", "재현 안 됨"]


@dataclass
class ReportDoc:
    label: str  # 업로드 폴더명 (같은 문서를 여러 번 올려도 구분)
    doc_key: str
    results: List[RowResult]
    note: str = ""


def sheet_name(rnd: Round, run_id: str, at: datetime) -> str:
    return f"KC_{rnd.file_tag}_결과_{run_id}_{at.strftime('%Y%m%d-%H%M%S')}.xlsx"


CAND_KINDS = {"missing": "누락", "latex": "LaTeX"}


def option_rows(rnd: Round, order: List[str]) -> List[dict]:
    by_id = {t.id: t for t in rnd.tickets}
    return [{"tab": ticket_tab(rnd, i), "id": i, "scope": by_id[i].scope, "ticket": by_id[i].label,
             "vendor": by_id[i].vendor, "desc": by_id[i].desc} for i in order]


def ticket_tab(rnd: Round, ticket: str) -> str:
    return f"{rnd.ticket_ids().index(ticket) + 1}_{ticket}"


def _cells(rnd: Round, d: ReportDoc, rr: RowResult) -> list:
    doc = rnd.docs[d.doc_key]
    r = rr.row
    return [doc.vendor, d.label, r.pages, r.tickets, r.kind, r.expected, rr.actual, rr.verdict, doc.drive_url]


def upload_groups(docs: List[ReportDoc]) -> list:
    """같은 문서를 여러 번 올린 실행: (문서 키, 행, 업로드별 Sample)."""
    by = {}
    for d in docs:
        for rr in d.results:
            by.setdefault((d.doc_key, rr.row.key), (d.doc_key, rr.row, []))[2].append(Sample(d.label, rr.status))
    return list(by.values())


def write_report(path: Path, rnd: Round, docs: List[ReportDoc], tickets: List[str], meta: Dict[str, str],
                 failed: Optional[Dict[str, str]] = None, unmatched: Optional[List[str]] = None,
                 repeats: Optional[list] = None) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    failed = failed or {}
    unmatched = unmatched or []
    order = [t for t in rnd.ticket_ids() if t in tickets]

    data = {
        "meta": dict(meta, round=rnd.name, revised=rnd.revised, tickets=order, options=option_rows(rnd, order)),
        "documents": [
            {"label": d.label, "doc_key": d.doc_key, "rows": [
                {"pages": rr.row.pages, "tickets": rr.row.tickets, "kind": rr.row.kind,
                 "expected": rr.row.expected, "actual": rr.actual, "verdict": rr.verdict,
                 "status": rr.status, "drive_url": rnd.docs[d.doc_key].drive_url,
                 "checks": [{"name": c.name, "ticket": c.ticket, "status": c.status} for c in rr.checks],
                 "evidence": rr.evidence}
                for rr in d.results]}
            for d in docs
        ],
        "unmatched": unmatched,
        "failed": failed,
    }
    path.with_suffix(".json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    wb = Workbook()
    ws = wb.active
    ws.title = "요약"
    ws.append([NOTICE])
    ws["A1"].font = Font(bold=True)
    for label, value in [("QA 차수", rnd.name), ("기준 수정일", rnd.revised), ("고른 티켓", ", ".join(order)),
                         ("실행자", meta.get("실행자", "")), ("시각", meta.get("시각", ""))]:
        ws.append([label, value])
    ws.append([])
    ws.append(SUMMARY_COLS)
    head = ws.max_row
    for c in ws[head]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="E9ECEF")
    for d in docs:
        c = Counter(rr.verdict for rr in d.results)
        known = sum(c[x] for x in _KNOWN)
        ws.append([rnd.docs[d.doc_key].vendor, d.label, len(d.results), c["Pass"], c["Fail"], c["검토 필요"],
                   c["재현"], c["재현 안 됨"], len(d.results) - known, d.note])
    for name, err in failed.items():
        ws.append(["", name, 0, "", "", "", "", "", "", err])
    for name in unmatched:
        ws.append(["", name, 0, "", "", "", "", "", "", "골든셋 아님 (파싱 결과만 저장)"])
    for i, w in enumerate([12, 52, 8, 8, 8, 10, 8, 10, 8, 40], start=1):
        ws.column_dimensions[ws.cell(head, i).column_letter].width = w

    ws = wb.create_sheet("검증 옵션")  # 화면의 검증 옵션 표와 같은 내용 + 탭 이름·행 수
    ws.append(["탭", "범위", "티켓", "대상 문서", "확인 내용", "행 수"])
    for o in option_rows(rnd, order):
        n = sum(1 for d in docs for rr in d.results if any(c.ticket == o["id"] for c in rr.checks))
        ws.append([o["tab"], o["scope"], o["ticket"], o["vendor"], o["desc"], n])
    _style(ws, [14, 18, 28, 10, 70, 8])

    with_run = any(c.run_id for d in docs for rr in d.results for c in rr.checks)  # 누적 시트
    for t in order:
        ws = wb.create_sheet(ticket_tab(rnd, t))
        ws.append(MAIN_COLS + (["실행 ID"] if with_run else []) + ["근거"])
        for d in docs:
            for rr in d.results:
                if any(c.ticket == t for c in rr.checks):
                    ev = json.dumps(rr.evidence[:30], ensure_ascii=False)
                    runs = [", ".join(sorted({c.run_id for c in rr.checks if c.run_id}))] if with_run else []
                    ws.append(_cells(rnd, d, rr) + runs + [ev[:32000]])
        _style(ws, [8, 40, 12, 22, 10, 60, 60, 12, 30] + ([24] if with_run else []) + [80])
        _paint(ws, 8)

    reps = repeat_rows(rnd, upload_groups(docs) if repeats is None else repeats)
    if reps:  # 같은 문서를 2회 이상 판정한 행: 일관성·결함 발생 빈도
        ws = wb.create_sheet("반복 실행")
        ws.append(REPEAT_COLS)
        for r in reps:
            ws.append(repeat_cells(r))
            if not r["consistent"]:
                ws.cell(ws.max_row, 9).fill = PatternFill("solid", fgColor=FILL["검토 필요"])
        _style(ws, [8, 40, 12, 22, 10, 50, 6, 20, 12, 12, 60])
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")

    cands = [(d, rr, e) for d in docs for rr in d.results for e in rr.evidence if e.get("kind") in CAND_KINDS]
    if cands:  # 1차: 누락·LaTeX 후보를 한 줄씩 (검토자가 원본과 대조)
        ws = wb.create_sheet("후보")
        ws.append(["문서", "티켓", "쪽", "종류", "단어 수", "내용", "이유"])
        for d, rr, e in cands:
            ws.append([d.label, rr.row.tickets, e.get("page"), CAND_KINDS[e["kind"]], e.get("words"),
                       (e.get("text") or e.get("latex") or "")[:32000], e.get("reason", "")])
        _style(ws, [40, 14, 6, 8, 8, 100, 20])

    wb.save(path)
    return path
