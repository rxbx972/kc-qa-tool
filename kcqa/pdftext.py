"""원본 PDF의 쪽별 텍스트 (1차: page_content와 비교용).

업로드 순간 임시 PDF에서 뽑아 실행 폴더에 `source_pages.json`으로 둔다. PDF 파일 자체는 저장하지 않는다.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Union

SOURCE_FILE = "source_pages.json"


def extract_pages(pdf: Path) -> List[dict]:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf), strict=False)
    return [{"page": i, "text": page.extract_text() or ""} for i, page in enumerate(reader.pages, 1)]


def save_pages(folder: Path, pages: Optional[List[dict]], error: str = "") -> None:
    data = {"pages": pages or [], "error": error} if error else {"pages": pages or []}
    (Path(folder) / SOURCE_FILE).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def load_pages(folder: Path) -> Optional[Dict[Union[int, str], str]]:
    """{쪽 번호: 텍스트}. 파일이 없으면 None, 추출 실패면 {"_error": 메시지}."""
    p = Path(folder) / SOURCE_FILE
    if not p.exists():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    if data.get("error"):
        return {"_error": data["error"]}
    return {int(x["page"]): x.get("text") or "" for x in data.get("pages") or []}
