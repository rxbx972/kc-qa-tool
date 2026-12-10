"""차수별 누적 결과: "문서 × 판정 행 × 확인" 단위로 최신 결과를 합친다.

- 일부 티켓만 돌린 실행은 그 확인만 갱신한다(다른 확인은 그대로).
- 행 판정은 행에 속한 확인들의 최신 결과로 다시 계산한다.
- 업로드마다 행별 판정 상태를 history에 쌓아 반복 실행 일관성·결함 발생 빈도를 낸다.
- 파일: output/ledger/<차수 id>.json
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from .analyzer import CheckOutcome, RowResult, _combine_status, combine
from .repeat import Sample
from .report import ReportDoc, write_report
from .rounds.base import Round

_LOCK = threading.Lock()  # 누적 갱신은 프로세스 안에서 한 번에 하나씩


def ledger_path(out_root: Path, round_id: str) -> Path:
    return Path(out_root) / "ledger" / f"{round_id}.json"


class Ledger:
    def __init__(self, path: Path, rnd: Round):
        self.path = Path(path)
        self.rnd = rnd
        self.entries: Dict[str, dict] = self._load()

    def _load(self) -> Dict[str, dict]:
        if self.path.exists():
            return json.loads(self.path.read_text(encoding="utf-8"))
        return {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(self.entries, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def summary(self) -> dict:
        """누적된 문서 수 / 차수 문서 수 / 마지막 갱신 시각."""
        done = [e for k, e in self.entries.items() if k in self.rnd.docs]
        times = [e.get("updated_at") for e in done if e.get("updated_at")]
        return {"docs": len(done), "docs_total": len(self.rnd.docs), "updated_at": max(times) if times else None}

    def update(self, run_id: str, filename: str, doc_key: str, results: List[RowResult], upload: str = "") -> None:
        """upload: 실행 안 업로드 폴더. 같은 업로드를 다시 분석하면 이력을 새로 쌓지 않고 그 업로드의 행 판정을 덮어쓴다."""
        now = datetime.now().isoformat(timespec="seconds")
        upload = upload or filename
        with _LOCK:
            self.entries = self._load()  # 다른 인스턴스가 쓴 내용 위에 합친다
            e = self.entries.setdefault(doc_key, {"checks": {}})
            e.update(filename=filename, run_id=run_id, updated_at=now)
            hist = e.setdefault("history", [])
            h = next((h for h in hist if h["run_id"] == run_id and h.get("upload", h["filename"]) == upload), None)
            if h is None:
                h = {"run_id": run_id, "upload": upload, "filename": filename, "rows": {}}
                hist.append(h)
            h["at"] = now
            for rr in results:  # 일부 티켓만 다시 분석해도 나머지 확인 결과는 남기고 행 판정을 다시 계산
                r = h["rows"].setdefault(rr.row.key, {"checks": {}})
                if isinstance(r["checks"], list):  # 이전 형식
                    r["checks"] = {}
                r["checks"].update({str(c.index): c.status for c in rr.checks})
                r["status"] = _combine_status([r["checks"][k] for k in sorted(r["checks"], key=int)])
            for rr in results:
                for c in rr.checks:
                    e["checks"][f"{rr.row.key}#{c.index}"] = {
                        "name": c.name, "ticket": c.ticket, "status": c.status, "actual": c.actual,
                        "evidence": c.evidence, "run_id": run_id, "at": now,
                    }
            self._save()

    def row_results(self, doc_key: str) -> List[RowResult]:
        checks = (self.entries.get(doc_key) or {}).get("checks") or {}
        out = []
        for row in self.rnd.rows_for(doc_key):
            outs = []
            for i in range(len(row.checks)):
                c = checks.get(f"{row.key}#{i}")
                if c:
                    t = row.check_tickets[i] if i < len(row.check_tickets) else c["ticket"]  # 티켓 배정이 바뀌어도 현재 기준으로
                    outs.append(CheckOutcome(i, c["name"], t, c["status"], c["actual"],
                                             c.get("evidence") or [], c.get("run_id") or ""))
            if outs:
                out.append(combine(row, outs))
        return out

    def repeat_groups(self) -> list:
        """행마다 그 행의 확인을 모두 돌린 업로드만 모은다(일부 티켓만 돌린 실행은 그 행에서 빼고 셈)."""
        out = []
        for key in self.rnd.docs:
            hist = (self.entries.get(key) or {}).get("history") or []
            for row in self.rnd.rows_for(key):
                full = list(range(len(row.checks)))
                samples = [Sample(f"{h['run_id']} · {h['filename']}", r["status"]) for h in hist
                           for r in [h["rows"].get(row.key)] if r and sorted(int(k) for k in r["checks"]) == full]
                out.append((key, row, samples))
        return out

    def write_xlsx(self, path: Path) -> Path:
        docs = []
        for key in self.rnd.docs:
            e = self.entries.get(key)
            if not e:
                continue
            docs.append(ReportDoc(e.get("filename") or key, key, self.row_results(key), note=f"run {e.get('run_id')}"))
        meta = {"실행자": "누적", "시각": datetime.now().strftime("%Y-%m-%d %H:%M")}
        return write_report(Path(path), self.rnd, docs, self.rnd.ticket_ids(), meta, repeats=self.repeat_groups())
