"""
Unit tests for ServerVista's simulation engine (simulator.py).
"""

from simulator import (
    HARD_BOUNDS,
    MAX_DELTAS,
    SCENARIO_TARGETS,
    TICK_INTERVAL_SECONDS,
    generate_initial_reading,
    generate_next_reading,
    generate_restart_reading,
)


def test_initial_reading_within_normal_bounds():
    reading = generate_initial_reading("Normal")
    assert 10.0 <= reading["cpu_percent"] <= 45.0
    assert 30.0 <= reading["ram_percent"] <= 65.0
    assert 20.0 <= reading["storage_percent"] <= 75.0
    assert 30.0 <= reading["response_time_ms"] <= 150.0
    assert reading["uptime_seconds"] >= 0


def test_all_scenarios_stay_within_hard_bounds():
    for scenario in SCENARIO_TARGETS:
        reading = generate_initial_reading(scenario)
        for _ in range(30):
            reading = generate_next_reading(reading, scenario=scenario)
            for metric, (low, high) in HARD_BOUNDS.items():
                assert low <= reading[metric] <= high


def test_gradual_changes_respect_max_deltas():
    prev = generate_initial_reading("Normal")
    nxt = generate_next_reading(prev, scenario="High CPU")
    for metric, max_delta in MAX_DELTAS.items():
        assert abs(nxt[metric] - prev[metric]) <= max_delta + 0.1
    assert nxt["uptime_seconds"] == prev["uptime_seconds"] + TICK_INTERVAL_SECONDS


def test_scenario_behavior_converges_to_targets():
    # High CPU
    reading = generate_initial_reading("Normal")
    for _ in range(30):
        reading = generate_next_reading(reading, scenario="High CPU")
    assert 75.0 <= reading["cpu_percent"] <= 96.0

    # Memory pressure
    for _ in range(30):
        reading = generate_next_reading(reading, scenario="Memory pressure")
    assert 80.0 <= reading["ram_percent"] <= 97.0

    # Slow responses
    for _ in range(30):
        reading = generate_next_reading(reading, scenario="Slow responses")
    assert 350.0 <= reading["response_time_ms"] <= 900.0

    # Recovery trends back to Normal ranges
    for _ in range(40):
        reading = generate_next_reading(reading, scenario="Recovery")
    assert 10.0 <= reading["cpu_percent"] <= 45.0
    assert 30.0 <= reading["ram_percent"] <= 65.0
    assert 30.0 <= reading["response_time_ms"] <= 150.0


def test_restart_resets_uptime_and_preserves_storage():
    prev = {
        "cpu_percent": 88.5,
        "ram_percent": 91.0,
        "storage_percent": 62.4,
        "response_time_ms": 420.0,
        "uptime_seconds": 3600,
    }
    restarted = generate_restart_reading(prev, scenario="Normal")
    assert restarted["uptime_seconds"] == 0
    assert restarted["storage_percent"] == 62.4
    assert restarted["cpu_percent"] < prev["cpu_percent"]
