"""실행(run) 목록: 실행 폴더의 run.json으로 저장·복원, 옵션 없는 실행 7일 뒤 삭제."""
from __future__ import annotations

import json
import shutil
import threading
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from .jobs import TERMINAL_STATES, Item, Run

RESTART_ERROR = "실패(서버 재시작)"
KEEP_DAYS = 7


def run_to_json(run: Run) -> dict:
    return {
        "id": run.id, "user": run.user, "created_at": run.created_at, "option": run.option,
        "sheets": run.sheets, "done": run.done, "error": run.error,
        "items": [asdict(it) for it in run.items],
    }


def run_from_json(d: dict, runs_root: Path) -> Run:
    items = [Item(**it) for it in d.get("items") or []]
    return Run(d["id"], Path(runs_root) / d["id"], items, user=d.get("user", ""),
               created_at=d.get("created_at", ""), option=d.get("option"), sheets=d.get("sheets") or [],
               done=bool(d.get("done")), error=d.get("error"))


class RunStore:
    def __init__(self, runs_root: Path):
        self.root = Path(runs_root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._runs: Dict[str, Run] = {}
        self._lock = threading.RLock()

    def add(self, run: Run) -> None:
        with self._lock:
            self._runs[run.id] = run

    def get(self, rid: str) -> Optional[Run]:
        with self._lock:
            return self._runs.get(rid)

    def list(self) -> List[Run]:
        with self._lock:
            return sorted(self._runs.values(), key=lambda r: (r.created_at, r.id), reverse=True)

    def save(self, run: Run) -> None:
        with self._lock:
            self._runs.setdefault(run.id, run)
            if not run.dir.exists():  # 정리로 지워진 실행
                return
            p = run.dir / "run.json"
            tmp = run.dir / "run.json.tmp"
            tmp.write_text(json.dumps(run_to_json(run), ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(p)

    def restore(self) -> int:
        n = 0
        for p in sorted(self.root.glob("*/run.json")):
            try:
                run = run_from_json(json.loads(p.read_text(encoding="utf-8")), self.root)
            except Exception as e:
                print(f"[kc-qa] run.json 읽기 실패: {p.parent.name}: {type(e).__name__}")
                continue
            for it in run.items:
                (run.dir / it.folder / "source.pdf").unlink(missing_ok=True)
            if not run.done:
                for it in run.items:
                    if it.state not in TERMINAL_STATES:
                        it.state, it.error = "실패", RESTART_ERROR
                run.done, run.error = True, RESTART_ERROR
            self.add(run)
            self.save(run)
            n += 1
        return n

    def cleanup(self, now: datetime, days: int = KEEP_DAYS) -> List[str]:
        """옵션 없는 완료 실행 중 days일 지난 것을 지운다. 옵션 실행·진행 중 실행은 남긴다."""
        cutoff = now - timedelta(days=days)
        gone = []
        with self._lock:
            for run in list(self._runs.values()):
                if run.option or not run.done or run.analyzing:
                    continue
                try:
                    created = datetime.fromisoformat(run.created_at)
                except ValueError:
                    continue
                if created < cutoff:
                    shutil.rmtree(run.dir, ignore_errors=True)
                    del self._runs[run.id]
                    gone.append(run.id)
        return gone
