"""Unit tests for weather and load risk classification rules."""

import math
import pytest

from api.services.risk import (
    RiskLevel,
    apply_load_rules,
    calculate_overall_risk,
    classify_rain_risk,
    classify_snow_risk,
    classify_wind_risk,
)


@pytest.mark.parametrize(
    ("wind_mph", "expected"),
    [
        (0.0, RiskLevel.LOW),
        (24.99, RiskLevel.LOW),
        (25.0, RiskLevel.MODERATE),
        (34.99, RiskLevel.MODERATE),
        (35.0, RiskLevel.HIGH),
        (44.99, RiskLevel.HIGH),
        (45.0, RiskLevel.SEVERE),
        (54.99, RiskLevel.SEVERE),
        (55.0, RiskLevel.NO_TRAVEL),
        (80.0, RiskLevel.NO_TRAVEL),
        (None, RiskLevel.UNAVAILABLE),
        (math.nan, RiskLevel.UNAVAILABLE),
    ],
)
def test_classify_wind_risk_boundaries(wind_mph: float | None, expected: RiskLevel) -> None:
    assert classify_wind_risk(wind_mph) == expected


@pytest.mark.parametrize(
    ("rain_in_hr", "expected"),
    [
        (0.0, RiskLevel.LOW),
        (0.099, RiskLevel.LOW),
        (0.10, RiskLevel.MODERATE),
        (0.249, RiskLevel.MODERATE),
        (0.25, RiskLevel.HIGH),
        (0.499, RiskLevel.HIGH),
        (0.50, RiskLevel.SEVERE),
        (1.00, RiskLevel.SEVERE),
        (1.01, RiskLevel.NO_TRAVEL),
        (None, RiskLevel.UNAVAILABLE),
        (math.nan, RiskLevel.UNAVAILABLE),
    ],
)
def test_classify_rain_risk_boundaries(rain_in_hr: float | None, expected: RiskLevel) -> None:
    assert classify_rain_risk(rain_in_hr) == expected


@pytest.mark.parametrize(
    ("snow_in_hr", "expected"),
    [
        (0.0, RiskLevel.LOW),
        (0.499, RiskLevel.LOW),
        (0.5, RiskLevel.MODERATE),
        (0.999, RiskLevel.MODERATE),
        (1.0, RiskLevel.HIGH),
        (1.999, RiskLevel.HIGH),
        (2.0, RiskLevel.SEVERE),
        (3.0, RiskLevel.SEVERE),
        (3.01, RiskLevel.NO_TRAVEL),
        (None, RiskLevel.UNAVAILABLE),
        (math.nan, RiskLevel.UNAVAILABLE),
    ],
)
def test_classify_snow_risk_boundaries(snow_in_hr: float | None, expected: RiskLevel) -> None:
    assert classify_snow_risk(snow_in_hr) == expected


def test_load_rules_exact_thresholds() -> None:
    # 45 to <55 mph + load > 30,000 lb -> No Travel
    level_at_30k, esc_30k = apply_load_rules(RiskLevel.SEVERE, 45.0, 30_000)
    assert level_at_30k == RiskLevel.SEVERE
    assert esc_30k is False

    level_over_30k, esc_over_30k = apply_load_rules(RiskLevel.SEVERE, 45.0, 30_001)
    assert level_over_30k == RiskLevel.NO_TRAVEL
    assert esc_over_30k is True

    # 35 to <45 mph + load > 40,000 lb -> Severe
    level_at_40k, esc_40k = apply_load_rules(RiskLevel.HIGH, 35.0, 40_000)
    assert level_at_40k == RiskLevel.HIGH
    assert esc_40k is False

    level_over_40k, esc_over_40k = apply_load_rules(RiskLevel.HIGH, 35.0, 40_001)
    assert level_over_40k == RiskLevel.SEVERE
    assert esc_over_40k is True

    # >=55 mph -> No Travel for any load (even light load)
    level_55_light, _ = apply_load_rules(RiskLevel.NO_TRAVEL, 55.0, 1_000)
    assert level_55_light == RiskLevel.NO_TRAVEL


def test_calculate_overall_risk_worst_wins_and_reason() -> None:
    # Rain drives High while wind and snow are Low
    result = calculate_overall_risk(wind_mph=15.0, rain_in_hr=0.30, snow_in_hr=0.0, load_weight_lb=20_000)
    assert result.level == RiskLevel.HIGH
    assert "rain 0.30 in/hr" in result.reason

    # Load escalation drives Severe at 38 mph wind + 45,000 lb load
    escalated = calculate_overall_risk(wind_mph=38.0, rain_in_hr=0.05, snow_in_hr=0.0, load_weight_lb=45_000)
    assert escalated.level == RiskLevel.SEVERE
    assert escalated.load_escalated is True
    assert "45,000 lb" in escalated.reason


def test_missing_data_is_never_low_risk() -> None:
    result = calculate_overall_risk(wind_mph=10.0, rain_in_hr=None, snow_in_hr=0.0, load_weight_lb=20_000)
    assert result.level == RiskLevel.UNAVAILABLE
    assert "rain" in result.reason
