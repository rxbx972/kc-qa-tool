"""QA 차수 목록. 차수 추가 = 이 폴더에 하위 패키지(ROUND 정의) 추가.

목록은 최신 차수가 먼저(폴더 이름의 숫자를 버전처럼 비교: v2_0_10_1 > v2_0_5_1 > v1_0_0_2).
"""
from __future__ import annotations

import importlib
import pkgutil
import re
from typing import Dict, Tuple

from .base import Round


def round_sort_key(name: str) -> Tuple:
    return tuple(int(x) if x.isdigit() else x for x in re.findall(r"\d+|[^\d_]+", name))


def load_rounds() -> Dict[str, Round]:
    """최신 차수가 먼저인 순서."""
    out: Dict[str, Round] = {}
    for m in sorted(pkgutil.iter_modules(__path__), key=lambda m: round_sort_key(m.name), reverse=True):
        if not m.ispkg:
            continue
        mod = importlib.import_module(f"{__name__}.{m.name}")
        rnd = getattr(mod, "ROUND", None)
        if isinstance(rnd, Round):
            out[m.name] = rnd
    return out
