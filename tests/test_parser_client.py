import httpx
import pytest

from kcqa.parser_client import ParserClient, ParserError, load_settings


def make_client(handler, **kw):
    http = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://x")
    return ParserClient("https://x", "k", http=http, poll_interval=0, **kw)


def test_upload_sends_key_and_returns_id(tmp_path):
    seen = {}

    def handler(req):
        seen["key"] = req.headers.get("X-API-KEY")
        seen["path"] = req.url.path
        return httpx.Response(200, json={"documentId": "abc"})

    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF-1.4")
    assert make_client(handler).upload(f) == "abc"
    assert seen == {"key": "k", "path": "/v2/documents/"}


def test_wait_polls_until_success():
    calls = []

    def handler(req):
        calls.append(req.url.path)
        st = "PROCESSING" if len(calls) == 1 else "SUCCESS"
        return httpx.Response(200, json={"status": st, "progress": 10})

    assert make_client(handler).wait("d1")["status"] == "SUCCESS"
    assert calls == ["/v2/documents/d1/status"] * 2


def test_wait_failed_raises():
    def handler(req):
        return httpx.Response(200, json={"status": "FAILED", "error": "boom"})

    with pytest.raises(ParserError, match="FAILED"):
        make_client(handler).wait("d1")


def test_http_401_raises():
    def handler(req):
        return httpx.Response(401, json={"detail": "Invalid API Key"})

    with pytest.raises(ParserError) as e:
        make_client(handler).get_json("d1")
    assert "401" in str(e.value)
    assert "'k'" not in str(e.value) and " k " not in str(e.value)


def test_get_json_and_md():
    def handler(req):
        if req.url.path.endswith("/json"):
            return httpx.Response(200, json={"documents": []})
        return httpx.Response(200, text="# md")

    c = make_client(handler)
    assert c.get_json("d") == {"documents": []}
    assert c.get_md("d") == "# md"


def test_missing_api_key(monkeypatch, tmp_path):
    monkeypatch.delenv("KC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="KC_API_KEY"):
        load_settings(env_file=tmp_path / "none.env")


def test_settings_from_env_file(monkeypatch, tmp_path):
    monkeypatch.delenv("KC_API_KEY", raising=False)
    monkeypatch.delenv("KC_BASE_URL", raising=False)
    env = tmp_path / ".env"
    env.write_text("KC_API_KEY=secret\nKC_BASE_URL=https://example.test/\n")
    s = load_settings(env_file=env)
    assert s.api_key == "secret"
    assert s.base_url == "https://example.test"


def test_settings_require_base_url(tmp_path, monkeypatch):
    monkeypatch.delenv("KC_API_KEY", raising=False)
    monkeypatch.delenv("KC_BASE_URL", raising=False)
    env = tmp_path / ".env"
    env.write_text("KC_API_KEY=secret\n")
    with pytest.raises(RuntimeError, match="KC_BASE_URL"):
        load_settings(env)
