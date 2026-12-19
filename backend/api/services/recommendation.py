"""Route risk aggregation, strict ranking, and explanation generation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from .risk import RISK_SCORES, RiskLevel, worse_risk


@dataclass(frozen=True)
class CheckpointRiskInput:
    """Minimal checkpoint data needed for segment risk & route ranking."""

    mile_marker: float
    risk_level: RiskLevel
    reason: str = ""


@dataclass(frozen=True)
class RouteEvaluationInput:
    """Input route metrics and evaluated checkpoints."""

    route_id: str
    name: str
    distance_miles: float
    duration_seconds: int
    checkpoints: Sequence[CheckpointRiskInput]


@dataclass(frozen=True)
class RouteRiskSummary:
    """Aggregated segment miles, eligibility, rank, and explanation for one route."""

    route_id: str
    name: str
    distance_miles: float
    duration_seconds: int
    miles_by_risk: dict[str, float]
    average_risk: Optional[float]
    incomplete_forecast: bool
    eligible: bool
    ineligibility_reasons: list[str]
    rank: Optional[int]


@dataclass(frozen=True)
class RecommendationResult:
    """Overall recommendation across candidate routes."""

    recommended_route_id: Optional[str]
    has_safe_route: bool
    headline: str
    explanation: str
    routes: list[RouteRiskSummary]


def _format_duration(seconds: int) -> str:
    total_minutes = max(0, round(seconds / 60))
    hours, minutes = divmod(total_minutes, 60)
    if hours == 0:
        return f"{minutes}m"
    if minutes == 0:
        return f"{hours}h"
    return f"{hours}h {minutes}m"


def evaluate_route_segments(route: RouteEvaluationInput) -> RouteRiskSummary:
    """Aggregate segment risks (worse of two end checkpoints) for a single route."""
    miles_by_risk: dict[str, float] = {level.value: 0.0 for level in RiskLevel}
    ineligibility_reasons: list[str] = []

    checkpoints = list(route.checkpoints)
    if len(checkpoints) < 2:
        return RouteRiskSummary(
            route_id=route.route_id,
            name=route.name,
            distance_miles=route.distance_miles,
            duration_seconds=route.duration_seconds,
            miles_by_risk=miles_by_risk,
            average_risk=None,
            incomplete_forecast=True,
            eligible=False,
            ineligibility_reasons=["Route has insufficient checkpoints for weather evaluation."],
            rank=None,
        )

    incomplete_forecast = any(cp.risk_level == RiskLevel.UNAVAILABLE for cp in checkpoints)
    weighted_score_sum = 0.0
    total_segment_miles = 0.0

    for i in range(len(checkpoints) - 1):
        start_cp = checkpoints[i]
        end_cp = checkpoints[i + 1]
        seg_miles = max(0.0, end_cp.mile_marker - start_cp.mile_marker)
        seg_risk = worse_risk(start_cp.risk_level, end_cp.risk_level)
        miles_by_risk[seg_risk.value] += seg_miles
        total_segment_miles += seg_miles
        if seg_risk == RiskLevel.UNAVAILABLE:
            incomplete_forecast = True
        else:
            weighted_score_sum += seg_miles * RISK_SCORES[seg_risk]

    rounded_miles = {k: round(v, 2) for k, v in miles_by_risk.items()}

    if incomplete_forecast:
        ineligibility_reasons.append("Incomplete weather forecast along one or more segments.")
        average_risk: Optional[float] = None
    elif total_segment_miles > 0:
        average_risk = round(weighted_score_sum / total_segment_miles, 3)
    else:
        average_risk = 0.0

    no_travel_miles = miles_by_risk[RiskLevel.NO_TRAVEL.value]
    if no_travel_miles > 0:
        no_travel_reasons = [
            cp.reason for cp in checkpoints if cp.risk_level == RiskLevel.NO_TRAVEL and cp.reason
        ]
        detail = f" ({no_travel_reasons[0]})" if no_travel_reasons else ""
        ineligibility_reasons.append(
            f"{no_travel_miles:.1f} miles rated No Travel{detail}."
        )

    eligible = (not incomplete_forecast) and (no_travel_miles == 0.0)

    return RouteRiskSummary(
        route_id=route.route_id,
        name=route.name,
        distance_miles=round(route.distance_miles, 2),
        duration_seconds=route.duration_seconds,
        miles_by_risk=rounded_miles,
        average_risk=average_risk,
        incomplete_forecast=incomplete_forecast,
        eligible=eligible,
        ineligibility_reasons=ineligibility_reasons,
        rank=None,
    )


def recommend_routes(routes: Sequence[RouteEvaluationInput]) -> RecommendationResult:
    """Evaluate, strictly rank eligible routes, and build a real-number explanation."""
    if not routes:
        return RecommendationResult(
            recommended_route_id=None,
            has_safe_route=False,
            headline="No safe route available",
            explanation="No routes were available to evaluate.",
            routes=[],
        )

    evaluated = [evaluate_route_segments(r) for r in routes]
    eligible = [r for r in evaluated if r.eligible]

    if not eligible:
        reasons_summary = "; ".join(
            f"{r.name}: {' '.join(r.ineligibility_reasons)}"
            for r in evaluated
            if r.ineligibility_reasons
        )
        explanation = (
            f"All {len(evaluated)} route options are ineligible for safe travel. "
            f"{reasons_summary} Consider delaying departure until severe weather clears."
        )
        return RecommendationResult(
            recommended_route_id=None,
            has_safe_route=False,
            headline="No safe route available",
            explanation=explanation,
            routes=evaluated,
        )

    # Strict lexicographic ranking:
    # 1. Fewest Severe miles
    # 2. Fewest High miles
    # 3. Lowest average risk
    # 4. Shortest travel time
    sorted_eligible = sorted(
        eligible,
        key=lambda r: (
            r.miles_by_risk[RiskLevel.SEVERE.value],
            r.miles_by_risk[RiskLevel.HIGH.value],
            r.average_risk if r.average_risk is not None else float("inf"),
            r.duration_seconds,
        ),
    )

    rank_map = {r.route_id: idx + 1 for idx, r in enumerate(sorted_eligible)}
    ranked_routes = [
        RouteRiskSummary(
            route_id=r.route_id,
            name=r.name,
            distance_miles=r.distance_miles,
            duration_seconds=r.duration_seconds,
            miles_by_risk=r.miles_by_risk,
            average_risk=r.average_risk,
            incomplete_forecast=r.incomplete_forecast,
            eligible=r.eligible,
            ineligibility_reasons=r.ineligibility_reasons,
            rank=rank_map.get(r.route_id),
        )
        for r in evaluated
    ]

    best = sorted_eligible[0]
    fastest_any = min(evaluated, key=lambda r: r.duration_seconds)
    fastest_eligible = min(sorted_eligible, key=lambda r: r.duration_seconds)

    best_severe = best.miles_by_risk[RiskLevel.SEVERE.value]
    best_high = best.miles_by_risk[RiskLevel.HIGH.value]
    best_avg = best.average_risk if best.average_risk is not None else 0.0

    parts = [
        f"{best.name} is recommended ({best.distance_miles:.1f} mi, {_format_duration(best.duration_seconds)}) "
        f"with {best_severe:.1f} Severe mi, {best_high:.1f} High mi, and {best_avg:.2f} average risk."
    ]

    if fastest_any.route_id != best.route_id:
        diff_min = round((best.duration_seconds - fastest_any.duration_seconds) / 60)
        if not fastest_any.eligible:
            parts.append(
                f"The fastest option ({fastest_any.name}, {_format_duration(fastest_any.duration_seconds)}) "
                f"is {diff_min} min faster but is ineligible: {' '.join(fastest_any.ineligibility_reasons)}"
            )
        else:
            fast_severe = fastest_eligible.miles_by_risk[RiskLevel.SEVERE.value]
            fast_high = fastest_eligible.miles_by_risk[RiskLevel.HIGH.value]
            fast_avg = fastest_eligible.average_risk if fastest_eligible.average_risk is not None else 0.0
            parts.append(
                f"Trade-off: {diff_min} min longer than {fastest_eligible.name} "
                f"({_format_duration(fastest_eligible.duration_seconds)}), which has "
                f"{fast_severe:.1f} Severe mi, {fast_high:.1f} High mi, and {fast_avg:.2f} average risk."
            )
    elif len(sorted_eligible) > 1:
        runner_up = sorted_eligible[1]
        run_severe = runner_up.miles_by_risk[RiskLevel.SEVERE.value]
        run_high = runner_up.miles_by_risk[RiskLevel.HIGH.value]
        run_avg = runner_up.average_risk if runner_up.average_risk is not None else 0.0
        diff_min = max(0, round((runner_up.duration_seconds - best.duration_seconds) / 60))

        tied_on_risk = (
            best_severe == run_severe
            and best_high == run_high
            and abs(best_avg - run_avg) < 1e-6
        )
        if tied_on_risk:
            parts.append(
                f"Tied on weather risk ({best_severe:.1f} Severe mi, {best_high:.1f} High mi, "
                f"{best_avg:.2f} avg risk) with {runner_up.name} — shorter travel time "
                f"({diff_min} min faster) decided it."
            )
        else:
            parts.append(
                f"Trade-off vs {runner_up.name}: {diff_min} min faster with "
                f"{best_severe:.1f} vs {run_severe:.1f} Severe mi, "
                f"{best_high:.1f} vs {run_high:.1f} High mi, and "
                f"{best_avg:.2f} vs {run_avg:.2f} avg risk."
            )

    return RecommendationResult(
        recommended_route_id=best.route_id,
        has_safe_route=True,
        headline=f"Recommended: {best.name}",
        explanation=" ".join(parts),
        routes=ranked_routes,
    )
