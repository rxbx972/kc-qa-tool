"""v1.0.0 2차 골든셋 12개 문서(가상 예시)와 이 차수 전용 파일명 매칭 규칙(판까지 맞춤).

VA 파일명에는 판 표시가 없어 Part·Chapter 번호로만 맞춘다.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Optional

from ..base import Doc

_DOC_LIST = [
    ("VA_Pt3_Ch10", "VA", "VA-RULES_Pt3_Ch10_sample.pdf", ""),
    ("VA_Pt4_Ch2", "VA", "VA-RULES_Pt4_Ch2_sample.pdf", ""),
    ("VA_Pt4_Ch6", "VA", "VA-RULES_Pt4_Ch6_sample.pdf", ""),
    ("VA_Pt4_Ch8", "VA", "VA-RULES_Pt4_Ch8_sample.pdf", ""),
    ("VA_Pt4_Ch9", "VA", "VA-RULES_Pt4_Ch9_sample.pdf", ""),
    ("VA_Pt6_Ch2", "VA", "VA-RULES_Pt6_Ch2_sample.pdf", ""),
    ("VA_Pt7_Ch2", "VA", "VA-RULES_Pt7_Ch2_sample.pdf", ""),
    ("VB_PartB", "VB", "VB-RULES_PartB_2025-07_sample.pdf", ""),
    ("VB_PartF", "VB", "VB-RULES_PartF_2025-07_sample.pdf", ""),
    ("VC_part-3", "VC", "VC-RULES_part-3-jul25_sample.pdf", ""),
    ("VC_part-4", "VC", "VC-RULES_part-4-jul25_sample.pdf", ""),
    ("VC_part-5c1", "VC", "VC-RULES_part-5c1-jul25_sample.pdf", ""),
]
DOCS: Dict[str, Doc] = {k: Doc(k, v, t, d) for k, v, t, d in _DOC_LIST}

_PATTERNS = [
    (re.compile(r"VA-RULES_(Pt\d+_Ch\d+)(?![0-9])", re.I), "VA_{}"),
    (re.compile(r"VB-RULES_(Part[A-Z])_2025-07", re.I), "VB_{}"),
    (re.compile(r"VC-RULES_(part-[0-9a-z]+)-jul25", re.I), "VC_{}"),
]


def match_doc(filename: str) -> Optional[Doc]:
    name = Path(filename).name
    for pat, fmt in _PATTERNS:
        m = pat.search(name)
        if m:
            token = m.group(1)
            for k in DOCS:
                if k.lower() == fmt.format(token).lower():
                    return DOCS[k]
    return None
