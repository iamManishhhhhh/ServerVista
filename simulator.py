"""
Simulation engine for ServerVista.

Generates realistic, fictional server performance metrics using bounded
randomness and gradual changes instead of jarring random jumps.
"""

import random

TICK_INTERVAL_SECONDS = 5

# Target operating ranges for each scenario.
# Format: (min_value, max_value)
SCENARIO_TARGETS = {
    "Normal": {
        "cpu_percent": (10.0, 45.0),
        "ram_percent": (30.0, 65.0),
        "storage_percent": (20.0, 75.0),
        "response_time_ms": (30.0, 150.0),
    },
    "High CPU": {
        "cpu_percent": (75.0, 96.0),
        "ram_percent": (45.0, 70.0),
        "storage_percent": (20.0, 75.0),
        "response_time_ms": (120.0, 300.0),
    },
    "Memory pressure": {
        "cpu_percent": (35.0, 65.0),
        "ram_percent": (80.0, 97.0),
        "storage_percent": (20.0, 75.0),
        "response_time_ms": (150.0, 400.0),
    },
    "Slow responses": {
        "cpu_percent": (30.0, 60.0),
        "ram_percent": (40.0, 70.0),
        "storage_percent": (20.0, 75.0),
        "response_time_ms": (350.0, 900.0),
    },
    "Recovery": {
        "cpu_percent": (10.0, 45.0),
        "ram_percent": (30.0, 65.0),
        "storage_percent": (20.0, 75.0),
        "response_time_ms": (30.0, 150.0),
    },
}

# Maximum change allowed per 5-second tick for each metric.
MAX_DELTAS = {
    "cpu_percent": 6.0,
    "ram_percent": 4.0,
    "storage_percent": 0.4,
    "response_time_ms": 35.0,
}

# Absolute physical bounds so simulated numbers never become impossible.
HARD_BOUNDS = {
    "cpu_percent": (0.0, 100.0),
    "ram_percent": (0.0, 100.0),
    "storage_percent": (0.0, 100.0),
    "response_time_ms": (5.0, 2000.0),
}


def _clamp(value: float, low: float, high: float) -> float:
    """Keep a number within [low, high]."""
    return max(low, min(high, value))


def _step_metric(
    current: float,
    target_min: float,
    target_max: float,
    max_delta: float,
    hard_min: float,
    hard_max: float,
) -> float:
    """
    Move `current` gradually toward [target_min, target_max] with small noise.

    If `current` is outside the target band, pull it steadily toward the band
    center so scenario changes feel smooth and believable.
    """
    if current < target_min:
        updated = _clamp(current + random.uniform(max_delta * 0.3, max_delta), hard_min, target_max)
    elif current > target_max:
        updated = _clamp(current - random.uniform(max_delta * 0.3, max_delta), target_min, hard_max)
    else:
        step = random.uniform(-max_delta * 0.6, max_delta * 0.6)
        updated = _clamp(current + step, target_min, target_max)

    return round(updated, 1)


def generate_initial_reading(scenario: str = "Normal") -> dict:
    """Create a realistic starting reading for a newly seeded server."""
    targets = SCENARIO_TARGETS.get(scenario, SCENARIO_TARGETS["Normal"])
    return {
        "cpu_percent": round(random.uniform(*targets["cpu_percent"]), 1),
        "ram_percent": round(random.uniform(*targets["ram_percent"]), 1),
        "storage_percent": round(random.uniform(25.0, 65.0), 1),
        "response_time_ms": round(random.uniform(*targets["response_time_ms"]), 1),
        "uptime_seconds": random.randint(600, 14400),
    }


def generate_next_reading(
    previous_reading: dict | None,
    scenario: str = "Normal",
    interval_seconds: int = TICK_INTERVAL_SECONDS,
) -> dict:
    """Generate the next gradual reading based on the previous reading and scenario."""
    if previous_reading is None:
        return generate_initial_reading(scenario)

    targets = SCENARIO_TARGETS.get(scenario, SCENARIO_TARGETS["Normal"])
    next_reading = {}

    for metric, (target_min, target_max) in targets.items():
        hard_min, hard_max = HARD_BOUNDS[metric]
        next_reading[metric] = _step_metric(
            current=float(previous_reading[metric]),
            target_min=target_min,
            target_max=target_max,
            max_delta=MAX_DELTAS[metric],
            hard_min=hard_min,
            hard_max=hard_max,
        )

    next_reading["uptime_seconds"] = int(previous_reading["uptime_seconds"]) + interval_seconds
    return next_reading


def generate_restart_reading(
    previous_reading: dict | None,
    scenario: str = "Normal",
) -> dict:
    """
    Simulate a server reboot.

    Uptime resets to 0, CPU/RAM/response time drop toward healthy startup values,
    and disk storage stays the same because files persist across reboots.
    """
    storage = (
        round(float(previous_reading["storage_percent"]), 1)
        if previous_reading is not None
        else round(random.uniform(25.0, 65.0), 1)
    )
    targets = SCENARIO_TARGETS.get(scenario, SCENARIO_TARGETS["Normal"])
    return {
        "cpu_percent": round(random.uniform(targets["cpu_percent"][0], min(targets["cpu_percent"][1], 35.0)), 1),
        "ram_percent": round(random.uniform(25.0, 45.0), 1),
        "storage_percent": storage,
        "response_time_ms": round(random.uniform(30.0, 110.0), 1),
        "uptime_seconds": 0,
    }
