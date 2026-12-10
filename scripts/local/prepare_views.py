#!/usr/bin/env python3
"""BYORig — Stage 2 Multi-View Turnaround Splitter & Gate-1 Input Auditor.

Pure Python (Pillow + NumPy; zero Blender required). Works for humanoids, quadrupeds/creatures,
garments, weapons, and props:
  1. Auto-segments horizontal multi-view turnaround sheets into N equal-scale square views.
  2. Computes cross-view vertical alignment spread (crown/top & sole/bottom).
  3. When `--asset-role body`, also measures armpit 3-segment clearance & A-Pose arm abduction angle.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image


def load_rgb_float(path: Path) -> np.ndarray:
    with Image.open(path) as raw:
        img = raw.convert("RGB")
        return np.asarray(img, dtype=np.float32) / 255.0


def save_rgb_png(arr: np.ndarray, out_path: Path, size: int) -> None:
    u8 = np.clip(arr * 255.0, 0.0, 255.0).round().astype(np.uint8)
    img = Image.fromarray(u8, mode="RGB").resize((size, size), Image.Resampling.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")


def detect_horizontal_spans(fg_mask: np.ndarray, min_width_px: int = 80) -> list[tuple[int, int]]:
    col_any = fg_mask.any(axis=0)
    spans: list[tuple[int, int]] = []
    in_s = False
    s0 = 0
    for x, v in enumerate(col_any):
        if v and not in_s:
            s0 = x
            in_s = True
        elif not v and in_s:
            if x - s0 > min_width_px:
                spans.append((s0, x))
            in_s = False
    if in_s and len(col_any) - s0 > min_width_px:
        spans.append((s0, len(col_any)))
    return spans


def measure_humanoid_front_apose(fg_front: np.ndarray) -> dict:
    """Measure armpit separation & A-Pose arm abduction angle on the front orthographic view."""
    h, _w = fg_front.shape
    armpit_slices = []
    arm_pts_l, arm_pts_r = [], []
    for frac in np.linspace(0.28, 0.46, 19):
        yi = int(h * frac)
        row = fg_front[yi]
        segs = []
        ins = False
        a = 0
        for xi, val in enumerate(row):
            if val and not ins:
                a = xi
                ins = True
            elif not val and ins:
                if xi - a > 8:
                    segs.append((a, xi))
                ins = False
        if ins and len(row) - a > 8:
            segs.append((a, len(row)))
        if len(segs) == 3:
            g_l = segs[1][0] - segs[0][1]
            g_r = segs[2][0] - segs[1][1]
            torso_w = max(segs[1][1] - segs[1][0], 1)
            armpit_slices.append(
                (round(float(frac), 3), round(g_l / torso_w * 100.0, 1), round(g_r / torso_w * 100.0, 1))
            )
            arm_pts_r.append((0.5 * (segs[0][0] + segs[0][1]), float(yi)))
            arm_pts_l.append((0.5 * (segs[2][0] + segs[2][1]), float(yi)))

    def fit_arm_angle(pts: list[tuple[float, float]]) -> float | None:
        if len(pts) < 4:
            return None
        xs = np.array([p[0] for p in pts])
        ys = np.array([p[1] for p in pts])
        slope = np.polyfit(ys, xs, 1)[0]
        return abs(math.degrees(math.atan(slope)))

    ang_l = fit_arm_angle(arm_pts_l)
    ang_r = fit_arm_angle(arm_pts_r)
    return {
        "armpit_3seg_slices": len(armpit_slices),
        "armpit_sample_slices": armpit_slices[::3],
        "arm_abduction_deg_left": round(ang_l, 1) if ang_l is not None else None,
        "arm_abduction_deg_right": round(ang_r, 1) if ang_r is not None else None,
    }


def split_turnaround_sheet(
    sheet_path: Path,
    out_dir: Path,
    view_names: list[str],
    asset_role: str = "prop",
    size: int = 1024,
    bg_threshold: float = 0.07,
    min_width_px: int = 80,
    pad_ratio: float = 1.10,
    anchor: str = "auto",
    crop_roi: tuple[float, float, float, float] | None = None,
) -> dict:
    arr = load_rgb_float(sheet_path)
    if crop_roi is not None:
        y0f, y1f, x0f, x1f = crop_roi
        if not (0.0 <= y0f < y1f <= 1.0 and 0.0 <= x0f < x1f <= 1.0):
            raise ValueError(f"Invalid crop_roi {crop_roi}: expected 0 <= y0 < y1 <= 1 and 0 <= x0 < x1 <= 1")
        H, W, _ = arr.shape
        arr = arr[int(H * y0f) : int(H * y1f), int(W * x0f) : int(W * x1f), :]
    bg = np.median(arr[:24, :24, :], axis=(0, 1))

    fg = np.linalg.norm(arr - bg[None, None, :], axis=-1) > bg_threshold
    spans = detect_horizontal_spans(fg, min_width_px=min_width_px)
    if len(spans) < len(view_names):
        raise RuntimeError(f"Expected at least {len(view_names)} views in {sheet_path}, detected {len(spans)}: {spans}")
    if len(spans) > len(view_names):
        spans = sorted(sorted(spans, key=lambda s: s[1] - s[0], reverse=True)[: len(view_names)], key=lambda s: s[0])

    boxes = []
    for x0, x1 in spans:
        rows = np.where(fg[:, x0:x1].any(axis=1))[0]
        boxes.append((x0, int(rows[0]), x1, int(rows[-1])))

    max_h = max(y1 - y0 + 1 for _, y0, _, y1 in boxes)
    max_w = max(x1 - x0 for x0, _, x1, _ in boxes)
    pad_box = int(max(max_h, max_w) * pad_ratio)

    effective_anchor = ("bottom" if asset_role in ("body", "creature") else "center") if anchor == "auto" else anchor
    view_info = {}
    for (x0, y0, x1, y1), nm in zip(boxes, view_names, strict=True):
        h_fig = y1 - y0 + 1
        w_fig = x1 - x0
        sq = np.empty((pad_box, pad_box, 3), dtype=np.float32)
        sq[:, :, :] = bg[None, None, :]
        ox = (pad_box - w_fig) // 2
        oy = (pad_box - int(pad_box * 0.05) - h_fig) if effective_anchor == "bottom" else (pad_box - h_fig) // 2
        oy = max(0, min(pad_box - h_fig, oy))
        sq[oy : oy + h_fig, ox : ox + w_fig, :] = arr[y0 : y1 + 1, x0:x1, :]
        out_p = out_dir / nm
        save_rgb_png(sq, out_p, size=size)
        view_info[nm] = {"x0": x0, "x1": x1, "y0": y0, "y1": y1, "h_px": h_fig, "w_px": w_fig}
        print(f"  [{nm:24s}] h={h_fig}px w={w_fig}px -> saved {size}x{size}", flush=True)

    ys_top = [b[1] for b in boxes]
    ys_bot = [b[3] for b in boxes]
    mean_h = float(np.mean([b[3] - b[1] for b in boxes]))
    top_spread_pct = (max(ys_top) - min(ys_top)) / max(mean_h, 1.0) * 100.0
    bot_spread_pct = (max(ys_bot) - min(ys_bot)) / max(mean_h, 1.0) * 100.0
    print(f"[GATE1-ALIGN] Top spread={top_spread_pct:.2f}% | Bottom spread={bot_spread_pct:.2f}%", flush=True)

    metrics: dict = {
        "sheet": str(sheet_path),
        "asset_role": asset_role,
        "anchor": effective_anchor,
        "views": view_info,
        "top_alignment_spread_pct": round(top_spread_pct, 2),
        "bottom_alignment_spread_pct": round(bot_spread_pct, 2),
    }
    if asset_role == "body":
        x0, y0, x1, y1 = boxes[0]
        h_metrics = measure_humanoid_front_apose(fg[y0 : y1 + 1, x0:x1])
        metrics.update(h_metrics)
        print(
            f"[GATE1-BODY] armpit_3seg={h_metrics['armpit_3seg_slices']}/19 | "
            f"arm_abduction L={h_metrics['arm_abduction_deg_left']} deg, R={h_metrics['arm_abduction_deg_right']} deg",
            flush=True,
        )
    return metrics


def main() -> None:
    ap = argparse.ArgumentParser(description="BYORig — Stage 2 Multi-View Splitter & Gate-1 Audit")
    ap.add_argument("--sheet", required=True, help="Path to multi-view turnaround image")
    ap.add_argument("--out-dir", required=True, help="Output directory for square orthographic views")
    ap.add_argument("--prefix", default="asset", help="Output filename prefix combined with --views suffixes (e.g. <prefix>_front.png)")
    ap.add_argument(
        "--views",
        default="front,left,back,right",
        help="Comma-separated view suffixes (e.g. front,left,back,right or front,back,side)",
    )
    ap.add_argument("--asset-role", choices=("body", "garment", "prop", "creature"), default="prop")
    ap.add_argument("--anchor", choices=("auto", "bottom", "center"), default="auto")
    ap.add_argument("--size", type=int, default=1024, help="Output square image resolution (default: 1024)")
    ap.add_argument("--bg-threshold", type=float, default=0.07)
    ap.add_argument("--min-width-px", type=int, default=80)
    ap.add_argument("--pad-ratio", type=float, default=1.10)
    ap.add_argument("--crop-roi", default="", help="Optional normalized ROI y0,y1,x0,x1 (e.g. 0.16,0.88,0.0,0.82)")
    ap.add_argument("--metrics-out", default="", help="Optional path to write Gate-1 metrics JSON")
    args = ap.parse_args()

    suffixes = [s.strip() for s in args.views.split(",") if s.strip()]
    if not suffixes:
        ap.error("--views must specify at least one view suffix")
    view_names = [f"{args.prefix}_{s}.png" for s in suffixes]
    roi = None
    if args.crop_roi:
        vals = [float(v) for v in args.crop_roi.split(",")]
        if len(vals) != 4:
            raise ValueError("--crop-roi must be 4 comma-separated floats: y0,y1,x0,x1")
        roi = (vals[0], vals[1], vals[2], vals[3])

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics = split_turnaround_sheet(
        sheet_path=Path(args.sheet),
        out_dir=out_dir,
        view_names=view_names,
        asset_role=args.asset_role,
        size=args.size,
        bg_threshold=args.bg_threshold,
        min_width_px=args.min_width_px,
        pad_ratio=args.pad_ratio,
        anchor=args.anchor,
        crop_roi=roi,
    )
    metrics_path = Path(args.metrics_out) if args.metrics_out else (out_dir / f"{args.prefix}_gate1_metrics.json")
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(f"GATE1_METRICS={metrics_path}")
    print("GATE1_PREPARE=OK")


if __name__ == "__main__":
    main()
