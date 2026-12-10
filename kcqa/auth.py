"""로그인: 서명된 세션 쿠키(12시간), 5회 실패 시 5분 잠금, 로그인 외 모든 경로 보호."""
from __future__ import annotations

import math
import secrets
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from .users import UserStore

SESSION_HOURS = 12
COOKIE = "kcqa_session"
PUBLIC = {("GET", "/login"), ("POST", "/api/login")}
LOGIN_PAGE = Path(__file__).resolve().parent.parent / "static" / "login.html"


class LoginGuard:
    """같은 아이디 max_fail회 연속 실패 → lock_seconds 동안 잠금."""

    def __init__(self, max_fail: int = 5, lock_seconds: int = 300, clock: Callable[[], float] = time.monotonic):
        self.max_fail, self.lock_seconds, self.clock = max_fail, lock_seconds, clock
        self._fails: Dict[str, int] = {}
        self._until: Dict[str, float] = {}
        self._lock = threading.Lock()

    def locked(self, name: str) -> int:
        with self._lock:
            left = self._until.get(name, 0) - self.clock()
            if left <= 0:
                if name in self._until:
                    del self._until[name]
                    self._fails.pop(name, None)
                return 0
            return math.ceil(left)

    def fail(self, name: str) -> None:
        with self._lock:
            n = self._fails.get(name, 0) + 1
            self._fails[name] = n
            if n >= self.max_fail:
                self._until[name] = self.clock() + self.lock_seconds

    def ok(self, name: str) -> None:
        with self._lock:
            self._fails.pop(name, None)
            self._until.pop(name, None)


class LoginBody(BaseModel):
    username: str
    password: str


def current_user(request: Request) -> str:
    return request.state.user


def install_auth(app: FastAPI, users: UserStore, secret: str, guard: LoginGuard) -> None:
    revoked: set = set()  # 로그아웃한 세션 id (서버 재시작 전까지)

    def user_of(request: Request):
        s = request.session
        name, sid, iat = s.get("user"), s.get("sid"), s.get("iat")
        if not (name and sid and isinstance(iat, (int, float))) or sid in revoked:
            return None
        if time.time() - iat > SESSION_HOURS * 3600:  # 로그인 시각 기준 고정 12시간 (쿠키 갱신으로 늘어나지 않음)
            return None
        if not users.exists(name):  # 계정을 지우면 열린 세션도 바로 끊는다
            return None
        return name

    @app.middleware("http")
    async def gate(request: Request, call_next):
        if (request.method, request.url.path) in PUBLIC:
            return await call_next(request)
        user = user_of(request)
        if not user:
            if request.url.path.startswith("/api/"):
                return JSONResponse({"detail": "로그인이 필요합니다"}, status_code=401)
            return RedirectResponse("/login", status_code=303)
        request.state.user = user
        return await call_next(request)

    # 나중에 추가한 미들웨어가 바깥 → 세션을 먼저 풀고 gate가 본다
    app.add_middleware(SessionMiddleware, secret_key=secret, session_cookie=COOKIE,
                       max_age=SESSION_HOURS * 3600, same_site="lax", https_only=False)

    @app.get("/login")
    def login_page():
        return FileResponse(LOGIN_PAGE)

    @app.post("/api/login")
    def login(body: LoginBody, request: Request):
        name = body.username.strip()
        left = guard.locked(name)
        if left:
            raise HTTPException(429, f"로그인 5회 실패로 잠겼습니다. {(left + 59) // 60}분 뒤 다시 시도하세요")
        if not users.check(name, body.password):
            guard.fail(name)
            raise HTTPException(401, "아이디 또는 비밀번호가 맞지 않습니다")
        guard.ok(name)
        request.session.clear()
        request.session.update(user=name, sid=secrets.token_hex(16), iat=int(time.time()))
        return {"user": name}

    @app.post("/api/logout")
    def logout(request: Request):
        sid = request.session.get("sid")
        if sid:
            revoked.add(sid)
        request.session.clear()
        return {"ok": True}

    @app.get("/api/me")
    def me(request: Request):
        return {"user": current_user(request)}
