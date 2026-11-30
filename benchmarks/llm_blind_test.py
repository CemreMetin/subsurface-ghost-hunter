"""
Blind test: can a vision LLM tell known Central Anatolian sites from candidates we already rejected?

  --prepare            0 PU, offline. Known A3 sites + rejected V8 mounds -> anonymous 3-panel PNGs
                       (5-yr RGB | NDMI z | BSI z) under data/benchmark_cache/llm_blind/, answer key in key.json.
  --run claude|gemini  Sends each panel (no names, no coordinates) and stores the verdicts.
  --score              Prints hits / false alarms per provider+model.

Positives are pushed through the same 7-band path as the negatives, so band count cannot give them away.
"""
import argparse
import base64
import csv
import glob
import json
import os
import random
import time
from pathlib import Path
from typing import Dict, List

import numpy as np

from benchmarks.a3_real_sites import v6_stack
from tools.v8_mound_hunt import spectral_metrics

OUT = Path("data/benchmark_cache/llm_blind")
A3 = Path("data/benchmark_cache/a3")
POSITIVES = ("kinik_hoyuk", "kultepe", "acemhoyuk", "faustinopolis", "turkmen_karahoyuk", "amorium")
N_NEGATIVES = 8
SEED = 2863

PROMPT = """You review Sentinel-2 evidence for buried archaeological sites (ploughed-down settlement mounds,
buried walls) on farmland in Central Anatolia. The image has three panels of the same 2 x 2 km tile,
each the 5-year median of the early-summer window, candidate at the centre (white ring, ~125 m radius):
  1. True-colour RGB.
  2. NDMI (moisture) z-score vs the surrounding ring; blue = drier than surroundings, red = wetter.
  3. BSI (bare soil) z-score vs the ring; red = more bare soil than surroundings.
Archaeological mounds on farmland usually show a compact, roughly round anomaly at the centre: drier
(blue in NDMI) and/or barer (red in BSI), not explained by a visible modern feature (village, road,
orchard, quarry, field boundary, river). Decide whether the centre looks like an archaeological site.
Answer "positive", "negative" or "uncertain", a confidence from 0 to 1, and one short reason."""

SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["positive", "negative", "uncertain"]},
        "confidence": {"type": "number"},
        "reason": {"type": "string"},
    },
    "required": ["verdict", "confidence", "reason"],
    "additionalProperties": False,
}


def a3_raw7(site: str) -> np.ndarray:
    d = np.load(A3 / f"{site}__spring_late.npz")
    raw = d["raw"].astype(np.float32)
    valid = np.all(np.isfinite(raw), axis=1, keepdims=True)
    st = v6_stack(raw)
    st[st == -9999.0] = np.nan
    return np.where(valid, st, np.nan)


def negative_items() -> List[Dict]:
    with open("triage_logs/rejected_mounds.csv", newline="") as f:
        hashes = list(dict.fromkeys(r["hash_id"] for r in csv.DictReader(f)))
    items = []
    for h in hashes:
        hit = glob.glob(f"data/v8_hunt/**/{h}_7b.npz", recursive=True)
        if hit:
            items.append({"truth": "negative", "source": h, "raw": np.load(hit[0])["raw"].astype(np.float32)})
    return items[:N_NEGATIVES]


def save_panel(views: Dict[str, np.ndarray], path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 3, figsize=(12, 4.3), dpi=100)
    panels = [("1 RGB", views["rgb"], None), ("2 NDMI z", views["ndmi"], "RdBu_r"), ("3 BSI z", views["bsi"], "RdBu_r")]
    for ax, (title, img, cmap) in zip(axes, panels):
        if cmap:
            ax.imshow(np.nan_to_num(img), cmap=cmap, vmin=-3, vmax=3)
        else:
            ax.imshow(img)
        h, w = img.shape[:2]
        ax.add_patch(plt.Circle(((w - 1) / 2, (h - 1) / 2), 125 / 7.8125, fill=False, color="white", lw=1.2))
        ax.set_title(title, fontsize=11)
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def prepare() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    items = [{"truth": "positive", "source": s, "raw": a3_raw7(s)} for s in POSITIVES] + negative_items()
    random.Random(SEED).shuffle(items)
    key = {}
    for i, it in enumerate(items, 1):
        cid = f"T{i:02d}"
        _, views = spectral_metrics(it["raw"], 7)
        save_panel(views, OUT / f"{cid}.png")
        key[cid] = {"truth": it["truth"], "source": it["source"]}
    (OUT / "key.json").write_text(json.dumps(key, indent=2))
    n_pos = sum(v["truth"] == "positive" for v in key.values())
    print(f"{len(key)} panels in {OUT} ({n_pos} positive, {len(key) - n_pos} negative).")


def ask_claude(png: bytes, model: str) -> Dict:
    import anthropic

    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=model,
        max_tokens=16000,
        output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.standard_b64encode(png).decode()}},
            {"type": "text", "text": PROMPT},
        ]}],
    )
    if resp.stop_reason == "refusal":
        return {"verdict": "refusal", "confidence": 0.0, "reason": str(resp.stop_details)}
    return json.loads(next(b.text for b in resp.content if b.type == "text"))


def ask_gemini(png: bytes, model: str) -> Dict:
    import requests

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{"parts": [
            {"inline_data": {"mime_type": "image/png", "data": base64.standard_b64encode(png).decode()}},
            {"text": PROMPT + "\nReply with JSON only: {\"verdict\": ..., \"confidence\": ..., \"reason\": ...}"},
        ]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    for attempt in range(6):  # Gemini returns 503 "high demand" in bursts
        try:
            r = requests.post(url, json=body, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=180)
            if r.status_code not in (429, 500, 503):
                break
        except requests.Timeout:
            r = None
        time.sleep(10 * 2 ** attempt)
    if r is None:
        raise TimeoutError(f"{model}: no answer after retries")
    r.raise_for_status()
    return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])


def run(provider: str, model: str) -> None:
    ask = ask_claude if provider == "claude" else ask_gemini
    rows = []
    for png in sorted(OUT.glob("T*.png")):
        ans = ask(png.read_bytes(), model)
        rows.append({"id": png.stem, "provider": provider, "model": model, **ans})
        print(f"{png.stem}: {ans['verdict']:9s} {ans['confidence']:.2f}  {ans['reason'][:90]}")
    out = OUT / f"results_{provider}_{model}.json"
    out.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved {out}")


def score() -> None:
    key = json.loads((OUT / "key.json").read_text())
    for f in sorted(OUT.glob("results_*.json")):
        rows = json.loads(f.read_text(encoding="utf-8"))
        pos = [r for r in rows if key[r["id"]]["truth"] == "positive"]
        neg = [r for r in rows if key[r["id"]]["truth"] == "negative"]
        hit = sum(r["verdict"] == "positive" for r in pos)
        unsure = sum(r["verdict"] == "uncertain" for r in pos)
        fa = sum(r["verdict"] == "positive" for r in neg)
        print(f"{f.stem}: known sites positive {hit}/{len(pos)} (+{unsure} uncertain), "
              f"rejected candidates called positive {fa}/{len(neg)}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--prepare", action="store_true")
    p.add_argument("--run", choices=("claude", "gemini"))
    p.add_argument("--model", default="")
    p.add_argument("--score", action="store_true")
    a = p.parse_args()
    if a.prepare:
        prepare()
    if a.run:
        run(a.run, a.model or ("claude-opus-5-5" if a.run == "claude" else "gemini-2.5-flash"))
    if a.score:
        score()


if __name__ == "__main__":
    main()
