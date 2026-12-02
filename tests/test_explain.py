"""해석 문장 수치 근거 점검 테스트 (API 없이 동작)"""
from __future__ import annotations

import pandas as pd

from app.explain import numbers_in, ungrounded_numbers

C01 = pd.DataFrame({"grp": ["패치 전", "패치 후"], "signups": [760, 570], "completed": [395, 365],
                    "completion_pct": [52.0, 64.0]})


def test_numbers_in():
    assert numbers_in("완료율은 64.0%로 52.0%보다 12.0%p 높아요") == [64.0, 52.0, 12.0]
    assert numbers_in("매출은 1,464만 원, 총 14,649,420원") == [14_640_000.0, 14_649_420.0]
    assert numbers_in("D7 리텐션과 v1.3 패치") == []


def test_grounded_values_and_difference():
    text = "네, 올랐어요. 패치 후 2주 가입자의 완료율은 64.0%로 패치 전(52.0%)보다 12.0%p 높아요."
    assert ungrounded_numbers(text, C01, "패치 전후 2주 비교") == []


def test_grounded_ratio_and_rounded_units():
    df = pd.DataFrame({"platform": ["ios", "android"], "arppu": [41050.0, 31627.0]})
    assert ungrounded_numbers("iOS ARPPU는 약 4.1만 원으로 안드로이드의 1.3배예요.", df) == []


def test_rounded_difference_with_trailing_zeros():
    df = pd.DataFrame({"platform": ["ios", "android"], "arppu": [41050.0, 31627.0]})
    assert ungrounded_numbers("iOS가 약 9,400원 더 높아요.", df) == []      # 실제 차이 9,423
    assert ungrounded_numbers("iOS가 약 9,800원 더 높아요.", df) == [9800.0]


def test_ungrounded_number_detected():
    text = "패치 후 완료율은 71.5%로 크게 올랐어요."
    assert ungrounded_numbers(text, C01) == [71.5]
