"""KC parser REST API client (upload → status polling → refined.json / md)."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx
from dotenv import dotenv_values

DEFAULT_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
TERMINAL = {"SUCCESS", "FAILED", "TERMINATED"}


class ParserError(Exception):
    pass


@dataclass
class Settings:
    api_key: str
    base_url: str


def load_settings(env_file: Optional[Path] = None) -> Settings:
    """Read KC_API_KEY / KC_BASE_URL from the process env, then the .env file."""
    file_vals = dotenv_values(env_file or DEFAULT_ENV_FILE)
    key = os.environ.get("KC_API_KEY") or file_vals.get("KC_API_KEY") or ""
    url = os.environ.get("KC_BASE_URL") or file_vals.get("KC_BASE_URL") or ""
    if not key.strip():
        raise RuntimeError("KC_API_KEY가 설정되지 않았습니다 (.env)")
    if not url.strip():
        raise RuntimeError("KC_BASE_URL이 설정되지 않았습니다 (.env)")
    return Settings(api_key=key.strip(), base_url=url.strip().rstrip("/"))


class ParserClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        http: Optional[httpx.Client] = None,
        poll_interval: float = 5.0,
        timeout: float = 3600,
    ):
        self.base_url = base_url.rstrip("/")
        self._headers = {"X-API-KEY": api_key}
        self.http = http or httpx.Client(base_url=self.base_url, timeout=120)
        self.poll_interval = poll_interval
        self.timeout = timeout

    def _request(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            r = self.http.request(method, path, headers=self._headers, **kw)
        except httpx.HTTPError as e:
            raise ParserError(f"{method} {path} 연결 실패: {type(e).__name__}") from None
        if r.status_code >= 400:
            detail = r.text[:300]
            raise ParserError(f"{method} {path} → HTTP {r.status_code}: {detail}")
        return r

    def upload(self, path: Path) -> str:
        with open(path, "rb") as f:
            r = self._request(
                "POST", "/v2/documents/",
                files={"file": (Path(path).name, f, "application/pdf")},
            )
        doc_id = r.json().get("documentId")
        if not doc_id:
            raise ParserError(f"업로드 응답에 documentId 없음: {r.text[:200]}")
        return doc_id

    def status(self, doc_id: str) -> dict:
        return self._request("GET", f"/v2/documents/{doc_id}/status").json()

    def wait(self, doc_id: str, on_progress=None) -> dict:
        start = time.monotonic()
        while True:
            st = self.status(doc_id)
            s = st.get("status")
            if on_progress:
                on_progress(st)
            if s == "SUCCESS":
                return st
            if s in TERMINAL:
                raise ParserError(f"파싱 {s}: {st.get('error') or ''}".strip())
            if time.monotonic() - start > self.timeout:
                raise ParserError(f"파싱 시간 초과({int(self.timeout)}초), 마지막 상태 {s}")
            time.sleep(self.poll_interval)

    def get_json(self, doc_id: str) -> dict:
        return self._request("GET", f"/v2/documents/{doc_id}/json").json()

    def get_md(self, doc_id: str) -> str:
        return self._request("GET", f"/v2/documents/{doc_id}/md").text
