"""옵션 분석: 실행 폴더의 refined.json으로 고른 티켓의 확인만 판정 → 시트 추가 + 차수 누적 갱신.

파싱 직후(옵션 실행)와 [다시 분석]이 같은 함수를 쓴다. parser는 다시 부르지 않는다.
"""
from __future__ import annotations

import json
import threading
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from .analyzer import analyze
from .jobs import Run
from .ledger import Ledger, ledger_path
from .pdftext import load_pages
from .report import ReportDoc, sheet_name, write_report
from .rounds.base import Round
from .runstore import RunStore

_LOCK = threading.Lock()  # 시트 이름 정하기·누적 갱신을 한 번에 하나씩


def _unique(run_dir: Path, name: str) -> str:
    stem, n = name[:-5], 1
    while (run_dir / name).exists():
        n += 1
        name = f"{stem}_{n}.xlsx"
    return name


def has_outputs(run: Run) -> bool:
    return any((run.dir / it.folder / "refined.json").exists() for it in run.items)


def run_analysis(run: Run, rnd: Round, tickets: List[str], user: str, out_root: Path, store: RunStore,
                 now: Optional[datetime] = None) -> dict:
    now = now or datetime.now()
    tickets = [t for t in rnd.ticket_ids() if t in set(tickets)]
    sel = set(tickets)
    run.analyzing = True
    try:
        with _LOCK:
            docs, failed, unmatched, ledger_updates = [], {}, [], []
            for it in run.items:
                doc = rnd.match_doc(it.filename)
                it.doc_key = doc.key if doc else None
                it.counts = {}
                it.counts_by_round[rnd.id] = {}
                it.tickets_by_round[rnd.id] = {}
                rj = run.dir / it.folder / "refined.json"
                if not doc:
                    unmatched.append(it.filename)
                    continue
                if not rj.exists():
                    failed[it.folder] = f"파싱 결과 없음 ({it.error})" if it.error else "파싱 결과 없음"
                    continue
                refined = json.loads(rj.read_text(encoding="utf-8"))
                pages = load_pages(rj.parent)
                if pages is not None:
                    refined["_pdf_pages"] = pages  # 1차: 원본 PDF 쪽별 텍스트와 비교
                results = analyze(rnd, doc.key, refined, sel)
                if not results:
                    continue  # 고른 티켓에 해당 판정 없음 → 산출물만
                it.counts = dict(Counter(r.verdict for r in results))
                it.counts_by_round[rnd.id] = it.counts
                it.tickets_by_round[rnd.id] = {
                    t: dict(Counter(r.verdict for r in results if any(c.ticket == t for c in r.checks)))
                    for t in tickets}
                docs.append(ReportDoc(it.folder, doc.key, results, note=it.filename))
                ledger_updates.append((it.filename, doc.key, results, it.folder))

            name = _unique(run.dir, sheet_name(rnd, run.id, now))
            meta = {"실행자": user, "시각": now.strftime("%Y-%m-%d %H:%M"), "실행": run.id}
            write_report(run.dir / name, rnd, docs, tickets, meta, failed=failed, unmatched=unmatched)
            led = Ledger(ledger_path(out_root, rnd.id), rnd)
            for filename, key, results, folder in ledger_updates:
                led.update(run.id, filename, key, results, upload=folder)

            sheet = {"name": name, "round": rnd.id, "tickets": tickets, "user": user,
                     "at": now.isoformat(timespec="seconds")}
            run.sheets.append(sheet)
            run.option = {"round": rnd.id, "tickets": tickets}
            run.error = None if run.error and run.error.startswith("분석 실패") else run.error
    finally:
        run.analyzing = False
        store.save(run)
    return sheet
