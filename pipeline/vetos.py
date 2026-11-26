from typing import Dict, Tuple


def run_archaeo_vetos(metrics: Dict[str, float]) -> Tuple[bool, str]:
    """
    Analytical vetos to kill obvious false alarms before they ever hit Sunday triage:
    1. Modern concrete/asphalt built-up areas (NDBI)
    2. Surface features already obvious on Google Earth (RGB visibility)
    3. One-off tractor tracks or single-year irrigation (temporal persistence)
    4. Random noise without right-angle or parallel structure
    """
    mean_ndbi = float(metrics.get("mean_ndbi", 0.0))
    rgb_visibility = float(metrics.get("rgb_visibility", 1.0))
    persistence = float(metrics.get("temporal_persistence", 0.0))
    line_count = int(metrics.get("line_count", 0))
    ortho_pairs = int(metrics.get("ortho_pairs", 0))
    parallel_pairs = int(metrics.get("parallel_pairs", 0))
    ghost_index = float(metrics.get("ghost_index", 0.0))

    if mean_ndbi > 0.08:
        return False, f"BUILT_UP (NDBI={mean_ndbi:.2f})"

    if rgb_visibility > 0.58:
        return False, f"SURFACE_VISIBLE (RGB={rgb_visibility:.2f})"

    if persistence < 0.55:
        return False, f"EPHEMERAL (Persistence={persistence:.2f})"

    if line_count < 4 or (ortho_pairs == 0 and parallel_pairs == 0):
        return False, f"NO_GEOMETRY (lines={line_count}, ortho={ortho_pairs}, par={parallel_pairs})"

    if ghost_index < 1.15:
        return False, f"LOW_GHOST_INDEX ({ghost_index:.2f})"

    return True, "PASSED"
