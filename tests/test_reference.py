import datetime as dt

from smsf_auditor.compliance.reference import (age_on, contribution_cutoff_for_age_75, minimum_pension,
                                               min_pension_factor)


def test_min_pension_factors():
    assert min_pension_factor(60) == 0.04
    assert min_pension_factor(70) == 0.05
    assert min_pension_factor(77) == 0.06
    assert min_pension_factor(96) == 0.14


def test_minimum_pension_rounding_and_pro_rata():
    assert minimum_pension(820_000, 70) == 41_000
    assert minimum_pension(123_456, 66) == 6_170  # 6,172.80 rounded to nearest $10
    # Commenced 1 January 2026: 181 of 365 days remain.
    assert minimum_pension(100_000, 66, dt.date(2026, 1, 1), 2026) == round(5000 * 181 / 365 / 10) * 10
    assert minimum_pension(100_000, 66, dt.date(2026, 6, 1), 2026) == 0


def test_age_and_contribution_cutoff():
    assert age_on(dt.date(1955, 3, 14), dt.date(2025, 7, 1)) == 70
    assert contribution_cutoff_for_age_75(dt.date(1950, 3, 14)) == dt.date(2025, 4, 28)
    assert contribution_cutoff_for_age_75(dt.date(1950, 12, 5)) == dt.date(2026, 1, 28)
