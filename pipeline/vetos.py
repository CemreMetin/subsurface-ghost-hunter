from typing import Dict, Tuple


def run_archaeo_vetos(metrics: Dict[str, float]) -> Tuple[bool, str]:
    """
    Analytical vetos to kill obvious false alarms before they ever hit Sunday triage:
    1. Modern concrete/asphalt built-up areas (NDBI)
    2. Mapped modern infrastructure: OpenStreetMap roads, tracks, canals and ditches
    3. Surface features already obvious on Google Earth (RGB visibility)
    4. One-off tractor tracks or single-year irrigation (temporal persistence)
    5. Modern parcel edges on the tile's dominant cadastral orientation
    6. Random noise: requires a closed right-angle structure (>= 2 right angles plus a
       side-by-side parallel pair), which a handful of random lines rarely produce
    """
    mean_ndbi = float(metrics.get("mean_ndbi", 0.0))
    rgb_visibility = float(metrics.get("rgb_visibility", 1.0))
    infra_ratio = float(metrics.get("infra_ratio", 0.0))
    cadastre_ratio = float(metrics.get("cadastre_ratio", 0.0))
    persistence = float(metrics.get("temporal_persistence", 0.0))
    line_count = int(metrics.get("line_count", 0))
    ortho_pairs = int(metrics.get("ortho_pairs", 0))
    parallel_pairs = int(metrics.get("parallel_pairs", 0))
    ghost_index = float(metrics.get("ghost_index", 0.0))

    if mean_ndbi > 0.08:
        return False, f"BUILT_UP (NDBI={mean_ndbi:.2f})"

    if infra_ratio > 0.50:
        return False, f"OSM_INFRA (ratio={infra_ratio:.2f})"

    if rgb_visibility > 0.40:
        return False, f"SURFACE_VISIBLE (RGB={rgb_visibility:.2f})"

    if cadastre_ratio > 0.70:
        return False, f"CADASTRE_ALIGNED (ratio={cadastre_ratio:.2f})"

    if persistence < 0.50:
        return False, f"EPHEMERAL (Persistence={persistence:.2f})"

    if line_count < 4 or ortho_pairs < 2 or parallel_pairs < 1:
        return False, f"NO_GEOMETRY (lines={line_count}, ortho={ortho_pairs}, par={parallel_pairs})"

    if ghost_index < 0.90:
        return False, f"LOW_GHOST_INDEX ({ghost_index:.2f})"

    return True, "PASSED"
