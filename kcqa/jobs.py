"""업로드 묶음(run) 파싱: 문서마다 KC parser 호출 → refined.json / refined.md 저장.

- KC API 동시 호출은 서버 전체 최대 3건(KC_SLOTS). 자리를 기다리는 문서는 "대기".
- 올린 PDF는 실행 폴더에 남기지 않는다: 업로드 순간에만 임시 폴더에 두고 바로 지운다.
- 판정 분석은 여기서 하지 않는다(옵션 실행이면 on_parsed에서 analysis.run_analysis).
"""
from __future__ import annotations

import json
import re
import tempfile
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .pdftext import extract_pages, save_pages

WORKERS = 3
KC_LIMIT = 3
KC_SLOTS = threading.BoundedSemaphore(KC_LIMIT)
TERMINAL_STATES = ("완료", "실패")


@dataclass
class Item:
    filename: str
    folder: str
    doc_key: Optional[str] = None
    state: str = "대기"  # 대기 → 업로드 → 파싱중 → 완료 | 실패
    progress: int = 0
    document_id: Optional[str] = None
    error: Optional[str] = None
    counts: Dict[str, int] = field(default_factory=dict)  # 마지막 분석의 판정 개수
    counts_by_round: Dict[str, Dict[str, int]] = field(default_factory=dict)  # 차수별 마지막 분석의 판정 개수
    # 차수별 · 티켓별 판정 개수 (시트 티켓 탭과 같은 기준: 그 티켓 확인이 있는 행)
    tickets_by_round: Dict[str, Dict[str, Dict[str, int]]] = field(default_factory=dict)


@dataclass
class Run:
    id: str
    dir: Path
    items: List[Item]
    user: str = ""
    created_at: str = ""
    option: Optional[dict] = None  # {"round": 차수 id, "tickets": [...]} — 마지막 분석 기준
    sheets: List[dict] = field(default_factory=list)  # {"name","round","tickets","user","at"}
    done: bool = False
    error: Optional[str] = None
    analyzing: bool = False  # 저장하지 않음


def _safe(name: str) -> str:
    stem = Path(name).stem
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", stem).strip(" .") or "document"


def _folders(names: List[str]) -> List[str]:
    """업로드마다 겹치지 않는 폴더 이름 (macOS 디스크는 대소문자를 구분하지 않으므로 소문자로 비교)."""
    used = set()
    out = []
    for n in names:
        base = _safe(n)
        name, k = base, 1
        while name.lower() in used:
            k += 1
            name = f"{base}_{k}"
        used.add(name.lower())
        out.append(name)
    return out


def _save_source_text(pdf: Path, folder: Path) -> None:
    """1차 비교용 원본 쪽별 텍스트. 실패해도 파싱은 계속한다."""
    try:
        save_pages(folder, extract_pages(pdf))
    except Exception as e:
        save_pages(folder, None, error=f"원본 PDF 텍스트 추출 실패: {e or type(e).__name__}")


def _process(run: Run, item: Item, data: bytes, client, save: Callable[[Run], None]) -> None:
    folder = run.dir / item.folder
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with KC_SLOTS:
            item.state = "업로드"
            save(run)
            # parser 쪽 문서 제목이 원본 이름이 되도록 원래 파일명으로 올린다. 임시 파일은 바로 지워진다.
            with tempfile.TemporaryDirectory() as tmp:
                named = Path(tmp) / Path(item.filename).name
                named.write_bytes(data)
                _save_source_text(named, folder)
                item.document_id = client.upload(named)
            (folder / "document_id.txt").write_text(item.document_id + "\n", encoding="utf-8")
            item.state = "파싱중"
            save(run)

            def on_progress(st):
                p = int(st.get("progress") or 0)
                if p != item.progress:
                    item.progress = p
                    save(run)

            status = client.wait(item.document_id, on_progress=on_progress)
            (folder / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
            refined = client.get_json(item.document_id)
            (folder / "refined.json").write_text(json.dumps(refined, ensure_ascii=False, indent=2), encoding="utf-8")
            try:
                (folder / "refined.md").write_text(client.get_md(item.document_id), encoding="utf-8")
            except Exception as e:  # md 없음은 분석에 영향 없음
                (folder / "refined.md.error.txt").write_text(str(e), encoding="utf-8")
        item.progress = 100
        item.state = "완료"
    except Exception as e:
        item.state = "실패"
        item.error = str(e) or type(e).__name__
        (folder / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        (folder / "source.pdf").unlink(missing_ok=True)  # 예전 방식으로 남은 원본이 있으면 지움
        save(run)


def new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]


def start_run(files: List[Tuple[str, bytes]], client, runs_root: Path, user: str = "",
              option: Optional[dict] = None, match_doc: Optional[Callable] = None, background: bool = True,
              on_saved: Optional[Callable[[Run], None]] = None,
              on_parsed: Optional[Callable[[Run], None]] = None) -> Run:
    rid = new_run_id()
    run_dir = Path(runs_root) / rid
    run_dir.mkdir(parents=True, exist_ok=True)
    names = [n for n, _ in files]
    items = []
    for name, folder in zip(names, _folders(names)):
        doc = match_doc(name) if (option and match_doc) else None
        items.append(Item(filename=name, folder=folder, doc_key=doc.key if doc else None))
    run = Run(rid, run_dir, items, user=user, created_at=datetime.now().isoformat(timespec="seconds"),
              option=dict(option) if option else None)
    save = on_saved or (lambda r: None)
    save(run)

    def work():
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            list(ex.map(lambda pair: _process(run, pair[0], pair[1][1], client, save), zip(items, files)))
        if on_parsed:
            try:
                on_parsed(run)
            except Exception as e:
                run.error = f"분석 실패: {e}"
        run.done = True
        save(run)

    if background:
        threading.Thread(target=work, daemon=True).start()
    else:
        work()
    return run
