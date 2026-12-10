"""계정 파일(users.json): {아이디: "pbkdf2_sha256$반복$salt$hash"}.

macOS 기본 Python(LibreSSL)에는 hashlib.scrypt가 없어 표준 hashlib.pbkdf2_hmac(SHA-256)을 쓴다.

사용:
  .venv/bin/python -m kcqa.users add <아이디>     # 비밀번호는 프롬프트로 입력(화면에 안 보임)
  .venv/bin/python -m kcqa.users remove <아이디>
  .venv/bin/python -m kcqa.users list
"""
from __future__ import annotations

import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
from pathlib import Path
from typing import Dict, List, Optional

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "users.json"
NAME_RE = re.compile(r"^[A-Za-z0-9._-]{2,32}$")
MIN_PW = 8
ITERATIONS = 600_000  # OWASP 권장값


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${h.hex()}"


def verify_password(stored: str, pw: str) -> bool:
    try:
        algo, n, salt, want = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), int(n))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(h.hex(), want)


_DUMMY = None


def _dummy_hash() -> str:
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password("dummy-password")
    return _DUMMY


class UserStore:
    def __init__(self, path: Path = DEFAULT_PATH):
        self.path = Path(path)
        self._cache = (None, {})  # (mtime_ns, data) — 요청마다 계정 확인할 때 파일을 다시 읽지 않게

    def _load(self) -> Dict[str, str]:
        try:
            mt = self.path.stat().st_mtime_ns
        except FileNotFoundError:
            return {}
        if self._cache[0] != mt:
            self._cache = (mt, json.loads(self.path.read_text(encoding="utf-8")))
        return dict(self._cache[1])

    def exists(self, name: str) -> bool:
        return name in self._load()

    def _save(self, data: Dict[str, str]) -> None:
        tmp = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def add(self, name: str, pw: str) -> None:
        """추가. 이미 있으면 비밀번호를 바꾼다."""
        if not NAME_RE.match(name or ""):
            raise ValueError("아이디는 영문·숫자·._- 2~32자")
        data = self._load()
        data[name] = hash_password(pw)
        self._save(data)

    def remove(self, name: str) -> bool:
        data = self._load()
        if name not in data:
            return False
        del data[name]
        self._save(data)
        return True

    def names(self) -> List[str]:
        return sorted(self._load())

    def check(self, name: str, pw: str) -> bool:
        stored = self._load().get(name)
        if not stored:
            verify_password(_dummy_hash(), pw)  # 없는 아이디도 비슷한 시간
            return False
        return verify_password(stored, pw)


def main(argv: Optional[List[str]] = None, path: Path = DEFAULT_PATH) -> int:
    argv = sys.argv[1:] if argv is None else argv
    store = UserStore(path)
    if not argv or argv[0] not in {"add", "remove", "list"} or (argv[0] != "list" and len(argv) != 2):
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "list":
        for n in store.names():
            print(n)
        return 0
    name = argv[1]
    if cmd == "remove":
        if store.remove(name):
            print(f"삭제했습니다: {name}")
            return 0
        print(f"없는 아이디: {name}")
        return 1
    if not NAME_RE.match(name):
        print("아이디는 영문·숫자·._- 2~32자로 정하세요.")
        return 1
    pw = getpass.getpass(f"{name} 비밀번호: ")
    pw2 = getpass.getpass("비밀번호 확인: ")
    if pw != pw2:
        print("두 비밀번호가 다릅니다. 다시 실행하세요.")
        return 1
    if len(pw) < MIN_PW:
        print(f"비밀번호는 {MIN_PW}자 이상으로 정하세요.")
        return 1
    existed = name in store.names()
    store.add(name, pw)
    print(("비밀번호를 바꿨습니다: " if existed else "계정을 추가했습니다: ") + name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
