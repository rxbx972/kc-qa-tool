import os
import stat

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from kcqa import users as usersmod
from kcqa.auth import LoginGuard, install_auth
from kcqa.users import UserStore, hash_password, verify_password

PW = "pw-12345678"


def test_hash_roundtrip():
    h = hash_password(PW)
    assert h.startswith("pbkdf2_sha256$600000$")
    assert verify_password(h, PW) and not verify_password(h, "x")
    assert hash_password(PW) != h  # salt


def test_store_add_remove(tmp_path):
    p = tmp_path / "users.json"
    s = UserStore(p)
    s.add("alice", PW)
    assert UserStore(p).names() == ["alice"]
    assert UserStore(p).check("alice", PW) and not UserStore(p).check("alice", "nope")
    assert not UserStore(p).check("ghost", PW)
    assert PW not in p.read_text(encoding="utf-8")
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    assert s.remove("alice") and UserStore(p).names() == []
    assert not s.remove("alice")
    with pytest.raises(ValueError):
        s.add("a b", PW)


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


def test_guard_locks_after_five():
    c = Clock()
    g = LoginGuard(clock=c)
    for _ in range(4):
        g.fail("u")
    assert g.locked("u") == 0
    g.fail("u")
    assert 0 < g.locked("u") <= 300
    c.t += 301
    assert g.locked("u") == 0
    g.fail("u")
    g.ok("u")
    for _ in range(4):
        g.fail("u")
    assert g.locked("u") == 0


@pytest.fixture
def mk(tmp_path):
    def make():
        store = UserStore(tmp_path / "users.json")
        if not store.names():
            store.add("alice", PW)
        app = FastAPI()
        install_auth(app, store, "secret-for-test", LoginGuard())

        @app.get("/api/runs")
        def runs():
            return []

        @app.get("/")
        def home():
            return {"home": True}

        return TestClient(app)
    return make


def _login(c, pw=PW):
    return c.post("/api/login", json={"username": "alice", "password": pw})


def test_protected_paths(mk):
    c = mk()
    assert c.get("/api/runs").status_code == 401
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert c.get("/login").status_code == 200


def test_login_flow(mk):
    c = mk()
    r = _login(c)
    assert r.status_code == 200 and r.json() == {"user": "alice"}
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc and "max-age=43200" in sc
    assert c.get("/api/me").json() == {"user": "alice"}
    assert c.get("/api/runs").status_code == 200


def test_wrong_password_401(mk):
    c = mk()
    r = _login(c, "bad")
    assert r.status_code == 401 and r.json()["detail"] == "아이디 또는 비밀번호가 맞지 않습니다"


def test_lockout_returns_429(mk):
    c = mk()
    for _ in range(5):
        assert _login(c, "bad").status_code == 401
    r = _login(c)
    assert r.status_code == 429 and "5회 실패" in r.json()["detail"]


def test_tampered_cookie_rejected(mk):
    c = mk()
    _login(c)
    val = c.cookies.get("kcqa_session")
    c.cookies.clear()
    c.cookies.set("kcqa_session", val[:-4] + "AAAA")
    assert c.get("/api/runs").status_code == 401


def test_logout_clears_session(mk):
    c = mk()
    _login(c)
    val = c.cookies.get("kcqa_session")
    assert c.post("/api/logout").status_code == 200
    assert c.get("/api/runs").status_code == 401
    c.cookies.set("kcqa_session", val)
    assert c.get("/api/runs").status_code == 401  # 로그아웃한 쿠키 재사용 불가


def test_cli_add_list_remove(tmp_path, monkeypatch, capsys):
    p = tmp_path / "users.json"
    answers = iter([PW, PW])
    monkeypatch.setattr(usersmod.getpass, "getpass", lambda prompt="": next(answers))
    assert usersmod.main(["add", "bob"], path=p) == 0
    assert usersmod.main(["list"], path=p) == 0
    assert usersmod.main(["remove", "bob"], path=p) == 0
    out = capsys.readouterr().out
    assert "bob" in out and PW not in out
    answers2 = iter([PW, "different1"])
    monkeypatch.setattr(usersmod.getpass, "getpass", lambda prompt="": next(answers2))
    assert usersmod.main(["add", "x1"], path=p) != 0
    assert UserStore(p).names() == []


def test_removed_user_session_rejected(mk, tmp_path):
    c = mk()
    _login(c)
    assert c.get("/api/runs").status_code == 200
    UserStore(tmp_path / "users.json").remove("alice")
    assert c.get("/api/runs").status_code == 401


def test_session_fixed_12h_limit(mk, monkeypatch):
    from kcqa import auth
    c = mk()
    t = [1_000_000.0]
    monkeypatch.setattr(auth.time, "time", lambda: t[0])
    _login(c)
    t[0] += 11 * 3600
    assert c.get("/api/runs").status_code == 200  # 요청이 쿠키를 다시 써도
    t[0] += 1.5 * 3600
    assert c.get("/api/runs").status_code == 401  # 로그인 시각 기준 12시간이 지나면 만료
