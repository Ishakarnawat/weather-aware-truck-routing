"""Pure weather and load risk classification functions for WeatherRoute."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class RiskLevel(str, Enum):
    """Ordered weather risk levels plus Unavailable for missing data."""

    LOW = "Low"
    MODERATE = "Moderate"
    HIGH = "High"
    SEVERE = "Severe"
    NO_TRAVEL = "No Travel"
    UNAVAILABLE = "Unavailable"


RISK_ORDER: dict[RiskLevel, int] = {
    RiskLevel.LOW: 0,
    RiskLevel.MODERATE: 1,
    RiskLevel.HIGH: 2,
    RiskLevel.SEVERE: 3,
    RiskLevel.NO_TRAVEL: 4,
    RiskLevel.UNAVAILABLE: 5,
}

RISK_SCORES: dict[RiskLevel, int] = {
    RiskLevel.LOW: 0,
    RiskLevel.MODERATE: 1,
    RiskLevel.HIGH: 2,
    RiskLevel.SEVERE: 3,
    RiskLevel.NO_TRAVEL: 4,
}


@dataclass(frozen=True)
class RiskAssessment:
    """Result of evaluating weather + load risk at a checkpoint."""

    level: RiskLevel
    reason: str
    wind_risk: RiskLevel
    rain_risk: RiskLevel
    snow_risk: RiskLevel
    load_escalated: bool = False


def _is_missing(value: Optional[float]) -> bool:
    return value is None or math.isnan(value)


def worse_risk(a: RiskLevel, b: RiskLevel) -> RiskLevel:
    """Return the more severe of two risk levels (Unavailable beats all)."""
    return a if RISK_ORDER[a] >= RISK_ORDER[b] else b


def classify_wind_risk(wind_mph: Optional[float]) -> RiskLevel:
    """Classify sustained wind speed (mph) into a base risk level."""
    if _is_missing(wind_mph):
        return RiskLevel.UNAVAILABLE
    assert wind_mph is not None
    if wind_mph < 25:
        return RiskLevel.LOW
    if wind_mph < 35:
        return RiskLevel.MODERATE
    if wind_mph < 45:
        return RiskLevel.HIGH
    if wind_mph < 55:
        return RiskLevel.SEVERE
    return RiskLevel.NO_TRAVEL


def classify_rain_risk(rain_in_hr: Optional[float]) -> RiskLevel:
    """Classify total rain rate (rain + showers, in/hr) into a risk level."""
    if _is_missing(rain_in_hr):
        return RiskLevel.UNAVAILABLE
    assert rain_in_hr is not None
    if rain_in_hr < 0.10:
        return RiskLevel.LOW
    if rain_in_hr < 0.25:
        return RiskLevel.MODERATE
    if rain_in_hr < 0.50:
        return RiskLevel.HIGH
    if rain_in_hr <= 1.00:
        return RiskLevel.SEVERE
    return RiskLevel.NO_TRAVEL


def classify_snow_risk(snow_in_hr: Optional[float]) -> RiskLevel:
    """Classify snowfall rate (in/hr) into a risk level."""
    if _is_missing(snow_in_hr):
        return RiskLevel.UNAVAILABLE
    assert snow_in_hr is not None
    if snow_in_hr < 0.5:
        return RiskLevel.LOW
    if snow_in_hr < 1.0:
        return RiskLevel.MODERATE
    if snow_in_hr < 2.0:
        return RiskLevel.HIGH
    if snow_in_hr <= 3.0:
        return RiskLevel.SEVERE
    return RiskLevel.NO_TRAVEL


def apply_load_rules(
    base_wind_risk: RiskLevel,
    wind_mph: Optional[float],
    load_weight_lb: float,
) -> tuple[RiskLevel, bool]:
    """Apply truck load weight escalation rules to wind risk.

    Rules:
    - wind >= 55 mph -> No Travel for any load
    - wind 45 to <55 mph with load > 30,000 lb -> No Travel
    - wind 35 to <45 mph with load > 40,000 lb -> Severe
    """
    if _is_missing(wind_mph) or base_wind_risk == RiskLevel.UNAVAILABLE:
        return RiskLevel.UNAVAILABLE, False
    assert wind_mph is not None

    if wind_mph >= 55:
        return RiskLevel.NO_TRAVEL, base_wind_risk != RiskLevel.NO_TRAVEL
    if 45 <= wind_mph < 55 and load_weight_lb > 30_000:
        return RiskLevel.NO_TRAVEL, True
    if 35 <= wind_mph < 45 and load_weight_lb > 40_000:
        return RiskLevel.SEVERE, True
    return base_wind_risk, False


def calculate_overall_risk(
    wind_mph: Optional[float],
    rain_in_hr: Optional[float],
    snow_in_hr: Optional[float],
    load_weight_lb: float,
) -> RiskAssessment:
    """Compute overall checkpoint risk as the worst of wind (with load rules), rain, and snow."""
    base_wind = classify_wind_risk(wind_mph)
    wind_risk, load_escalated = apply_load_rules(base_wind, wind_mph, load_weight_lb)
    rain_risk = classify_rain_risk(rain_in_hr)
    snow_risk = classify_snow_risk(snow_in_hr)

    if RiskLevel.UNAVAILABLE in (wind_risk, rain_risk, snow_risk):
        missing = []
        if wind_risk == RiskLevel.UNAVAILABLE:
            missing.append("wind")
        if rain_risk == RiskLevel.UNAVAILABLE:
            missing.append("rain")
        if snow_risk == RiskLevel.UNAVAILABLE:
            missing.append("snow")
        return RiskAssessment(
            level=RiskLevel.UNAVAILABLE,
            reason=f"Weather forecast unavailable ({', '.join(missing)} data missing).",
            wind_risk=wind_risk,
            rain_risk=rain_risk,
            snow_risk=snow_risk,
            load_escalated=load_escalated,
        )

    overall = worse_risk(wind_risk, worse_risk(rain_risk, snow_risk))

    if overall == RiskLevel.LOW:
        return RiskAssessment(
            level=RiskLevel.LOW,
            reason="Favorable conditions across wind, rain, and snow.",
            wind_risk=wind_risk,
            rain_risk=rain_risk,
            snow_risk=snow_risk,
            load_escalated=False,
        )

    drivers: list[str] = []
    if wind_risk == overall:
        assert wind_mph is not None
        if load_escalated:
            drivers.append(
                f"sustained wind {wind_mph:.0f} mph with {load_weight_lb:,.0f} lb load ({wind_risk.value})"
            )
        else:
            drivers.append(f"sustained wind {wind_mph:.0f} mph ({wind_risk.value})")
    if rain_risk == overall:
        assert rain_in_hr is not None
        drivers.append(f"rain {rain_in_hr:.2f} in/hr ({rain_risk.value})")
    if snow_risk == overall:
        assert snow_in_hr is not None
        drivers.append(f"snow {snow_in_hr:.2f} in/hr ({snow_risk.value})")

    reason = f"{overall.value} risk driven by " + " and ".join(drivers) + "."
    return RiskAssessment(
        level=overall,
        reason=reason,
        wind_risk=wind_risk,
        rain_risk=rain_risk,
        snow_risk=snow_risk,
        load_escalated=load_escalated,
    )
