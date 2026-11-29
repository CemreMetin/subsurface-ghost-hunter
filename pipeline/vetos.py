from typing import Dict, Tuple


def run_archaeo_vetos(metrics: Dict[str, float]) -> Tuple[bool, str]:
    """
    Window vetos on the geometry left after analyze_multiyear_tile has stripped OSM settlements,
    mapped OSM infrastructure, RGB-visible edges and cadastral segments one by one. Built-up areas
    come from OSM, not NDBI: dry bare Nigde soil scores NDBI > 0.08 just like concrete.
    1. Remaining geometry still largely visible on Google Earth (RGB visibility)
    2. One-off tractor tracks or single-year irrigation (net sign persistence)
    3. Random noise: requires a closed right-angle structure (>= 2 right angles plus a
       side-by-side parallel pair), which a handful of random lines rarely produce
    """
    rgb_visibility = float(metrics.get("rgb_visibility", 1.0))
    persistence = float(metrics.get("temporal_persistence", 0.0))
    line_count = int(metrics.get("line_count", 0))
    ortho_pairs = int(metrics.get("ortho_pairs", 0))
    parallel_pairs = int(metrics.get("parallel_pairs", 0))
    ghost_index = float(metrics.get("ghost_index", 0.0))

    if rgb_visibility > 0.40:
        return False, f"SURFACE_VISIBLE (RGB={rgb_visibility:.2f})"

    if persistence < 0.50:
        return False, f"EPHEMERAL (Persistence={persistence:.2f})"

    if line_count < 4 or ortho_pairs < 2 or parallel_pairs < 1:
        return False, f"NO_GEOMETRY (lines={line_count}, ortho={ortho_pairs}, par={parallel_pairs})"

    if ghost_index < 0.90:
        return False, f"LOW_GHOST_INDEX ({ghost_index:.2f})"

    return True, "PASSED"
