"""
Generate publication-ready dark-mode figures for the Sunday Hunter journal.
Never plots raw coordinates — safe to share in articles, LinkedIn, or the public repo.
"""
import os
from pathlib import Path

import cv2
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

OUT_DIR = Path("journal/figures")
BG = "#0f1218"
PANEL = "#171c26"
TEXT = "#e6edf5"
MUTED = "#94a3b8"
CYAN = "#00f0ff"
GREEN = "#39ff14"
AMBER = "#ff9f1c"
CORAL = "#ff5c77"


def _style_ax(ax):
    ax.set_facecolor(PANEL)
    for spine in ax.spines.values():
        spine.set_color("#2a3242")
    ax.tick_params(colors=MUTED, labelsize=8.5)
    ax.grid(True, color="#262e3d", linestyle="--", alpha=0.55)


def plot_week01_byproducts():
    paleo_path = Path("data/paleochannels.csv")
    springs_path = Path("data/subsurface_springs.csv")
    if not paleo_path.exists() or not springs_path.exists():
        print("CSV byproduct files not found, skipping byproducts overview.")
        return

    paleo = pd.read_csv(paleo_path)
    springs = pd.read_csv(springs_path)

    fig, axes = plt.subplots(1, 3, figsize=(16, 5.2), facecolor=BG)
    fig.suptitle(
        "Subsurface Ghost Hunter — Week 1 Real Niğde Sweep (24 Tiles · ~96 km² · 5-Year Stack)",
        color=TEXT,
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )

    # Panel 1: Spatial hotspots by tile index (no coordinates exposed)
    ax = axes[0]
    _style_ax(ax)
    tiles = np.arange(0, max(int(paleo["tile_index"].max()), int(springs["tile_index"].max())) + 1)
    p_counts = [int((paleo["tile_index"] == t).sum()) for t in tiles]
    s_counts = [int((springs["tile_index"] == t).sum()) for t in tiles]

    ax.bar(tiles, s_counts, color=CYAN, alpha=0.65, label=f"Subsurface Springs (n={len(springs)})")
    ax.bar(tiles, p_counts, bottom=s_counts, color=AMBER, alpha=0.9, label=f"Paleochannels (n={len(paleo)})")
    ax.set_title("Detections per 2x2 km Tile (Anonymous Index)", color=TEXT, fontsize=10, pad=8)
    ax.set_xlabel("Tile Index (cursor 0 -> 23)", color=MUTED, fontsize=9)
    ax.set_ylabel("Persistent Features Found", color=MUTED, fontsize=9)
    ax.legend(facecolor=PANEL, edgecolor="#2a3242", labelcolor=TEXT, fontsize=8.5)

    # Panel 2: Persistence vs Moisture Z-Score
    ax = axes[1]
    _style_ax(ax)
    ax.scatter(
        springs["persistence"] * 100,
        springs["ndmi_z"],
        s=22,
        c=CYAN,
        alpha=0.55,
        edgecolors="none",
        label="Springs / Cisterns",
    )
    ax.scatter(
        paleo["persistence"] * 100,
        paleo["ndmi_z"],
        s=46,
        c=AMBER,
        alpha=0.9,
        edgecolors="#0f1218",
        linewidths=0.6,
        label="Paleochannels",
    )
    ax.axvline(80, color=GREEN, linestyle=":", lw=1.1, alpha=0.8)
    ax.text(81, ax.get_ylim()[1] * 0.94, "4-5 / 5 yrs\npersistent", color=GREEN, fontsize=8)
    ax.set_title("5-Year Persistence vs. SWIR Moisture (NDMI Z)", color=TEXT, fontsize=10, pad=8)
    ax.set_xlabel("Temporal Persistence (%)", color=MUTED, fontsize=9)
    ax.set_ylabel("Mean SWIR Moisture Z-Score", color=MUTED, fontsize=9)
    ax.legend(facecolor=PANEL, edgecolor="#2a3242", labelcolor=TEXT, fontsize=8.5)

    # Panel 3: Morphological separation (Area vs Elongation)
    ax = axes[2]
    _style_ax(ax)
    ax.scatter(
        springs["area_px"],
        springs["elongation"],
        s=24,
        c=CYAN,
        alpha=0.6,
        label="Compact Wet Spots",
    )
    ax.scatter(
        paleo["area_px"],
        paleo["elongation"],
        s=48,
        c=AMBER,
        alpha=0.9,
        edgecolors="#0f1218",
        linewidths=0.6,
        label="Sinuous Channels",
    )
    ax.set_title("Morphology: Compact Springs vs. Sinuous Channels", color=TEXT, fontsize=10, pad=8)
    ax.set_xlabel("Connected Area (pixels, ~60 m²/px)", color=MUTED, fontsize=9)
    ax.set_ylabel("Elongation Ratio (major / minor)", color=MUTED, fontsize=9)
    ax.legend(facecolor=PANEL, edgecolor="#2a3242", labelcolor=TEXT, fontsize=8.5)

    plt.tight_layout(rect=[0, 0.02, 1, 0.92])
    out = OUT_DIR / "week01_byproducts_overview.png"
    fig.savefig(out, dpi=180, facecolor=BG)
    plt.close(fig)
    print(f"Saved {out}")


def plot_stadium_trap_explainer():
    """
    Visual before/after explainer of Week 1's '125m Stadium Trap':
    Shows a realistic 65m (~8 px) buried Roman villa with inter-year sub-pixel jitter
    failing V1 (minLineLength=16, hard cutoff) and passing V2 (minLineLength=8, soft persistence).
    """
    rng = np.random.default_rng(7)
    size = 96
    years = 5
    stack = np.zeros((years, size, size), dtype=np.float32)

    for y in range(years):
        base = rng.normal(0.0, 0.35, (size, size)).astype(np.float32)
        # Simulate realistic 0.5-1.0 px Sentinel-2 inter-year registration jitter
        jx = int(rng.choice([-1, 0, 0, 1]))
        jy = int(rng.choice([-1, 0, 0, 1]))
        # Realistic 85m x 85m Roman villa (~11 px wide, 2 px fuzzy wall)
        walls = np.zeros((size, size), dtype=np.float32)
        walls[41 + jy : 43 + jy, 41 + jx : 54 + jx] = -2.2
        walls[52 + jy : 54 + jy, 41 + jx : 54 + jx] = -2.2
        walls[41 + jy : 54 + jy, 41 + jx : 43 + jx] = -2.2
        walls[41 + jy : 54 + jy, 52 + jx : 54 + jx] = -2.2
        walls = cv2.GaussianBlur(walls, (3, 3), 0.7)
        stack[y] = base + walls

    # Zoom into the 40x40 center around the 85m villa for crystal-clear visual comparison
    stack = stack[:, 28:68, 28:68]

    med = np.median(stack, axis=0)
    pers = np.mean(stack < -0.95, axis=0).astype(np.float32)

    # V1 (Naive): hard cutoff >= 0.55, Canny(40,120), Hough(thresh=22, minLen=16)
    v1_sig = np.where(pers >= 0.55, np.abs(med), 0.0)
    v1_u8 = np.clip(v1_sig * 70.0, 0, 255).astype(np.uint8)
    v1_edges = cv2.Canny(v1_u8, 40, 120)
    v1_lines = cv2.HoughLinesP(v1_edges, 1, np.pi / 180, threshold=22, minLineLength=16, maxLineGap=5)

    # V2 (Calibrated): soft persistence^1.5 + sigma=0.8 blur, Canny(25,85), Hough(thresh=14, minLen=8)
    v2_sig = np.where(pers >= 0.40, np.abs(med) * np.power(pers, 1.5), 0.0)
    v2_smooth = cv2.GaussianBlur(v2_sig.astype(np.float32), (0, 0), 0.8)
    v2_u8 = np.clip(v2_smooth * 95.0, 0, 255).astype(np.uint8)
    v2_edges = cv2.Canny(v2_u8, 25, 85)
    v2_lines = cv2.HoughLinesP(v2_edges, 1, np.pi / 180, threshold=8, minLineLength=8, maxLineGap=3)

    fig, axes = plt.subplots(1, 3, figsize=(15, 5.0), facecolor=BG)
    fig.suptitle(
        "Week 1 Post-Mortem: Why V1 Found 0 Villas ('The 125m Stadium Trap') -> V2 Calibration",
        color=TEXT,
        fontsize=12.5,
        fontweight="bold",
        y=0.98,
    )

    axes[0].imshow(med, cmap="RdYlGn", vmin=-2.2, vmax=2.2)
    axes[0].set_title("Simulated ~85m Buried Roman Villa\n(5-Year Stack w/ Sub-Pixel Jitter)", color=TEXT, fontsize=10)

    axes[1].imshow(v1_u8, cmap="inferno")
    n1 = 0 if v1_lines is None else len(v1_lines)
    if v1_lines is not None:
        for row in np.asarray(v1_lines).reshape(-1, 4):
            axes[1].plot([row[0], row[2]], [row[1], row[3]], color=CORAL, lw=1.8)
    axes[1].set_title(f"V1 Naive (minLen=16px ≈ 125m)\nDetected Lines: {n1} -> BLIND", color=CORAL, fontsize=10)

    axes[2].imshow(v2_u8, cmap="inferno")
    n2 = 0 if v2_lines is None else len(v2_lines)
    if v2_lines is not None:
        for row in np.asarray(v2_lines).reshape(-1, 4):
            axes[2].plot([row[0], row[2]], [row[1], row[3]], color=CYAN, lw=1.8)
    axes[2].set_title(f"V2 Calibrated (minLen=8px ≈ 62m)\nDetected Lines: {n2} -> LOCKED ON", color=GREEN, fontsize=10)

    for ax in axes:
        ax.set_xticks([])
        ax.set_yticks([])

    plt.tight_layout(rect=[0, 0.02, 1, 0.90])
    out = OUT_DIR / "week01_stadium_trap_explainer.png"
    fig.savefig(out, dpi=180, facecolor=BG)
    plt.close(fig)
    print(f"Saved {out}")


def plot_v2_vs_v4_telemetry():
    log_path = Path("data/run_log.csv")
    if not log_path.exists():
        return
    df = pd.read_csv(log_path)
    if len(df) < 2:
        return

    fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.8), facecolor=BG)
    fig.suptitle(
        "Live Niğde Telemetry: V2 (Before Audit) vs. V4 (After Audit)",
        color=TEXT,
        fontsize=12.5,
        fontweight="bold",
        y=0.98,
    )

    labels = [f"Run #{i + 1}\n(tiles {int(r.tile_start)}-{int(r.tile_end)})" for i, r in df.iterrows()]
    x = np.arange(len(df))

    # Panel 1: Ghost candidates yielded
    ax = axes[0]
    _style_ax(ax)
    bars = ax.bar(x, df["candidates"], width=0.45, color=[CORAL if c == 0 else GREEN for c in df["candidates"]])
    for b, val in zip(bars, df["candidates"]):
        ax.text(b.get_x() + b.get_width() / 2, val + 0.15, str(int(val)), ha="center", color=TEXT, fontsize=11, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, color=TEXT, fontsize=9)
    ax.set_ylim(0, max(5, int(df["candidates"].max()) + 1.5))
    ax.set_ylabel("Ghost Candidates Saved (.npz)", color=MUTED, fontsize=9)
    ax.set_title("Subsurface Ghost Yield per 8-Tile Batch", color=TEXT, fontsize=10, pad=8)

    # Panel 2: Veto funnel breakdown
    ax = axes[1]
    _style_ax(ax)
    width = 0.18
    veto_cols = [
        ("veto_surface_visible", "Surface Visible", AMBER),
        ("veto_built_up", "Built-Up", CORAL),
        ("veto_ephemeral", "Ephemeral", CYAN),
        ("veto_no_geometry", "No Geometry", "#a78bfa"),
    ]
    for idx, (col, lbl, color) in enumerate(veto_cols):
        offset = (idx - 1.5) * width
        ax.bar(x + offset, df[col], width=width, color=color, alpha=0.88, label=lbl)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, color=TEXT, fontsize=9)
    ax.set_ylabel("Windows Vetoed", color=MUTED, fontsize=9)
    ax.set_title("Analytical Veto Breakdown (Live Runs)", color=TEXT, fontsize=10, pad=8)
    ax.legend(facecolor=PANEL, edgecolor="#2a3242", labelcolor=TEXT, fontsize=8.5)

    plt.tight_layout(rect=[0, 0.02, 1, 0.90])
    out = OUT_DIR / "week01_v2_vs_v4_telemetry.png"
    fig.savefig(out, dpi=180, facecolor=BG)
    plt.close(fig)
    print(f"Saved {out}")


def plot_latest_candidates_showcase():
    import glob

    files = sorted(glob.glob("pending_candidates/ghost_batch_*.npz"))
    if not files:
        return
    latest = files[-1]
    data = np.load(latest, allow_pickle=True)
    scalars = data["scalars"]
    order = np.argsort(-scalars[:, 0])[:4]
    n = len(order)
    if n == 0:
        return

    fig, axes = plt.subplots(n, 4, figsize=(14, 3.3 * n + 0.9), facecolor=BG)
    if n == 1:
        axes = np.expand_dims(axes, axis=0)

    fig.suptitle(
        f"First Real Niğde Subsurface Ghost Candidates (V4 · {os.path.basename(latest)} · Coordinates Redacted)",
        color=TEXT,
        fontsize=12.5,
        fontweight="bold",
        y=0.99,
    )

    col_titles = [
        "1. True Color RGB (Google Earth)",
        "2. 5-Year Crop-Mark (NDVI+RedEdge)",
        "3. 5-Year SWIR Moisture (NDMI)",
        "4. 5-Year Persistence + Geometry",
    ]

    for row_i, r in enumerate(order):
        hid = str(data["hash_ids"][r])
        ghost_idx, pers, rgb_vis, ndbi, n_lines, n_ortho, n_par, tile_i = scalars[r]

        axes[row_i, 0].imshow(data["rgb_patches"][r])
        axes[row_i, 1].imshow(data["cropmark_patches"][r], cmap="RdYlGn", vmin=-2.5, vmax=2.5)
        axes[row_i, 2].imshow(data["ndmi_patches"][r], cmap="BrBG", vmin=-2.5, vmax=2.5)
        axes[row_i, 3].imshow(data["persistence_patches"][r], cmap="inferno", vmin=0.0, vmax=1.0)
        ys, xs = np.where(data["edge_overlays"][r] > 0)
        if len(xs) > 0:
            axes[row_i, 3].scatter(xs, ys, s=2.0, c=CYAN, alpha=0.9, linewidths=0)

        row_label = (
            f"#{row_i + 1} ID:{hid[:8]} | Tile #{int(tile_i)}\n"
            f"Ghost:{ghost_idx:.2f} | Pers:{pers * 100:.0f}%\n"
            f"RGB:{rgb_vis * 100:.0f}% | Ortho:{int(n_ortho)} Par:{int(n_par)}"
        )
        axes[row_i, 0].set_ylabel(row_label, color=CYAN, fontsize=8.5, family="monospace", rotation=0, labelpad=95, va="center")

        for col_i in range(4):
            if row_i == 0:
                axes[row_i, col_i].set_title(col_titles[col_i], color=TEXT, fontsize=9.5, pad=6)
            axes[row_i, col_i].set_xticks([])
            axes[row_i, col_i].set_yticks([])

    plt.tight_layout(rect=[0.12, 0.01, 1, 0.96])
    out = OUT_DIR / "week01_v4_candidates_grid.png"
    fig.savefig(out, dpi=180, facecolor=BG)
    plt.close(fig)
    print(f"Saved {out}")


if __name__ == "__main__":
    os.makedirs(OUT_DIR, exist_ok=True)
    plot_week01_byproducts()
    plot_stadium_trap_explainer()
    plot_v2_vs_v4_telemetry()
    plot_latest_candidates_showcase()
