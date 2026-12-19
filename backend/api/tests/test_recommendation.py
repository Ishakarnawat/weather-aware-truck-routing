"""Unit tests for route segment risk aggregation and strict ranking."""

from api.services.recommendation import (
    CheckpointRiskInput,
    RouteEvaluationInput,
    evaluate_route_segments,
    recommend_routes,
)
from api.services.risk import RiskLevel


def test_segment_takes_worse_of_two_endpoints_and_computes_average_risk() -> None:
    route = RouteEvaluationInput(
        route_id="r1",
        name="Route A",
        distance_miles=50.0,
        duration_seconds=3600,
        checkpoints=[
            CheckpointRiskInput(mile_marker=0.0, risk_level=RiskLevel.LOW),
            CheckpointRiskInput(mile_marker=25.0, risk_level=RiskLevel.HIGH),
            CheckpointRiskInput(mile_marker=50.0, risk_level=RiskLevel.MODERATE),
        ],
    )
    summary = evaluate_route_segments(route)
    # Seg 1 (0..25): max(Low, High) = High (25 mi, score 2)
    # Seg 2 (25..50): max(High, Moderate) = High (25 mi, score 2)
    assert summary.miles_by_risk[RiskLevel.HIGH.value] == 50.0
    assert summary.miles_by_risk[RiskLevel.LOW.value] == 0.0
    assert summary.average_risk == 2.0
    assert summary.eligible is True


def test_strict_ranking_order_severe_then_high_then_avg_then_duration() -> None:
    # r_fast_severe: 10 Severe mi, fastest (1h)
    r_fast_severe = RouteEvaluationInput(
        route_id="r_fast_severe",
        name="Fast Severe",
        distance_miles=50.0,
        duration_seconds=3600,
        checkpoints=[
            CheckpointRiskInput(0.0, RiskLevel.SEVERE),
            CheckpointRiskInput(10.0, RiskLevel.LOW),
            CheckpointRiskInput(50.0, RiskLevel.LOW),
        ],
    )
    # r_more_high: 0 Severe mi, 25 High mi, 2h
    r_more_high = RouteEvaluationInput(
        route_id="r_more_high",
        name="More High",
        distance_miles=50.0,
        duration_seconds=7200,
        checkpoints=[
            CheckpointRiskInput(0.0, RiskLevel.HIGH),
            CheckpointRiskInput(25.0, RiskLevel.LOW),
            CheckpointRiskInput(50.0, RiskLevel.LOW),
        ],
    )
    # r_higher_avg: 0 Severe, 10 High, 40 Moderate -> avg = (10*2 + 40*1)/50 = 1.2, 2h
    r_higher_avg = RouteEvaluationInput(
        route_id="r_higher_avg",
        name="Higher Avg",
        distance_miles=50.0,
        duration_seconds=7200,
        checkpoints=[
            CheckpointRiskInput(0.0, RiskLevel.HIGH),
            CheckpointRiskInput(10.0, RiskLevel.MODERATE),
            CheckpointRiskInput(50.0, RiskLevel.MODERATE),
        ],
    )
    # r_slower_tie: 0 Severe, 10 High, 40 Low -> avg = (10*2 + 40*0)/50 = 0.4, 3h
    r_slower_tie = RouteEvaluationInput(
        route_id="r_slower_tie",
        name="Slower Tie",
        distance_miles=50.0,
        duration_seconds=10800,
        checkpoints=[
            CheckpointRiskInput(0.0, RiskLevel.HIGH),
            CheckpointRiskInput(10.0, RiskLevel.LOW),
            CheckpointRiskInput(50.0, RiskLevel.LOW),
        ],
    )
    # r_best: 0 Severe, 10 High, 40 Low -> avg = 0.4, 2h30m (beats r_slower_tie on time)
    r_best = RouteEvaluationInput(
        route_id="r_best",
        name="Best Route",
        distance_miles=50.0,
        duration_seconds=9000,
        checkpoints=[
            CheckpointRiskInput(0.0, RiskLevel.HIGH),
            CheckpointRiskInput(10.0, RiskLevel.LOW),
            CheckpointRiskInput(50.0, RiskLevel.LOW),
        ],
    )

    result = recommend_routes([r_fast_severe, r_more_high, r_higher_avg, r_slower_tie, r_best])
    assert result.has_safe_route is True
    assert result.recommended_route_id == "r_best"

    ranks = {r.route_id: r.rank for r in result.routes}
    assert ranks == {
        "r_best": 1,
        "r_slower_tie": 2,
        "r_higher_avg": 3,
        "r_more_high": 4,
        "r_fast_severe": 5,
    }
    assert "90 min longer" in result.explanation or "Trade-off" in result.explanation


def test_risk_tie_explains_time_decided_it() -> None:
    r1 = RouteEvaluationInput(
        route_id="r1",
        name="Route 1",
        distance_miles=50.0,
        duration_seconds=3600,
        checkpoints=[CheckpointRiskInput(0.0, RiskLevel.LOW), CheckpointRiskInput(50.0, RiskLevel.LOW)],
    )
    r2 = RouteEvaluationInput(
        route_id="r2",
        name="Route 2",
        distance_miles=55.0,
        duration_seconds=4500,
        checkpoints=[CheckpointRiskInput(0.0, RiskLevel.LOW), CheckpointRiskInput(55.0, RiskLevel.LOW)],
    )
    result = recommend_routes([r2, r1])
    assert result.recommended_route_id == "r1"
    assert "shorter travel time" in result.explanation.lower()
    assert "15 min faster" in result.explanation


def test_no_travel_and_incomplete_forecast_are_ineligible() -> None:
    r_no_travel = RouteEvaluationInput(
        route_id="r_nt",
        name="Windy Highway",
        distance_miles=40.0,
        duration_seconds=2400,
        checkpoints=[
            CheckpointRiskInput(0.0, RiskLevel.LOW),
            CheckpointRiskInput(20.0, RiskLevel.NO_TRAVEL, reason="sustained wind 60 mph"),
            CheckpointRiskInput(40.0, RiskLevel.LOW),
        ],
    )
    r_missing = RouteEvaluationInput(
        route_id="r_miss",
        name="Missing Data Route",
        distance_miles=40.0,
        duration_seconds=3000,
        checkpoints=[
            CheckpointRiskInput(0.0, RiskLevel.LOW),
            CheckpointRiskInput(40.0, RiskLevel.UNAVAILABLE, reason="wind data missing"),
        ],
    )

    result = recommend_routes([r_no_travel, r_missing])
    assert result.has_safe_route is False
    assert result.recommended_route_id is None
    assert result.headline == "No safe route available"
    assert "delay" in result.explanation.lower()
    assert all(not r.eligible for r in result.routes)
