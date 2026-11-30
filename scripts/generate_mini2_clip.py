"""Generate watertight 3D-printable STL + OpenSCAD models of the DJI Mini 2 C-clip mount."""

from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import List, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "models"


def _write_binary_stl(path: Path, triangles: List[Tuple[np.ndarray, np.ndarray, np.ndarray]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = b"DJI Mini 2 C-Clip Mount - SafeTrip Mangystau".ljust(80, b" ")
    with path.open("wb") as f:
        f.write(header)
        f.write(struct.pack("<I", len(triangles)))
        for v0, v1, v2 in triangles:
            n = np.cross(v1 - v0, v2 - v0)
            norm = np.linalg.norm(n)
            if norm > 1e-12:
                n = n / norm
            else:
                n = np.array([0.0, 0.0, 0.0])
            f.write(struct.pack("<3f", float(n[0]), float(n[1]), float(n[2])))
            f.write(struct.pack("<3f", float(v0[0]), float(v0[1]), float(v0[2])))
            f.write(struct.pack("<3f", float(v1[0]), float(v1[1]), float(v1[2])))
            f.write(struct.pack("<3f", float(v2[0]), float(v2[1]), float(v2[2])))
            f.write(struct.pack("<H", 0))


def _polygon_area_2d(pts: List[Tuple[float, float]]) -> float:
    a = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return 0.5 * a


def _point_in_tri(p, a, b, c) -> bool:
    def sign(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1 = sign(p, a, b)
    d2 = sign(p, b, c)
    d3 = sign(p, c, a)
    has_neg = (d1 < -1e-9) or (d2 < -1e-9) or (d3 < -1e-9)
    has_pos = (d1 > 1e-9) or (d2 > 1e-9) or (d3 > 1e-9)
    return not (has_neg and has_pos)


def _ear_clip_triangulate(pts: List[Tuple[float, float]]) -> List[Tuple[int, int, int]]:
    """Triangulate a simple 2D CCW polygon via ear clipping."""
    n = len(pts)
    indices = list(range(n))
    tris: List[Tuple[int, int, int]] = []
    guard = 0
    while len(indices) > 3 and guard < n * n:
        guard += 1
        ear_found = False
        m = len(indices)
        for i in range(m):
            i_prev = indices[(i - 1) % m]
            i_curr = indices[i]
            i_next = indices[(i + 1) % m]
            a, b, c = pts[i_prev], pts[i_curr], pts[i_next]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-9:
                continue
            inside = False
            for j in indices:
                if j in (i_prev, i_curr, i_next):
                    continue
                if _point_in_tri(pts[j], a, b, c):
                    inside = True
                    break
            if not inside:
                tris.append((i_prev, i_curr, i_next))
                indices.pop(i)
                ear_found = True
                break
        if not ear_found:
            break
    if len(indices) == 3:
        tris.append((indices[0], indices[1], indices[2]))
    return tris


def _build_c_clip_profile(
    body_w: float = 54.0,
    belly_w: float = 48.0,
    body_h: float = 44.5,
    wall: float = 2.6,
    spine_thick: float = 3.4,
    lip_inward: float = 5.5,
    lip_thick: float = 2.6,
    dovetail_neck_hw: float = 14.479,
    dovetail_outer_hw: float = 17.700,
    dovetail_h: float = 4.45,
) -> List[Tuple[float, float]]:
    """
    Build a smooth 2D CCW cross-section of the DJI Mini 2 C-clip with the EXACT
    dovetail rail ('ласточкин хвост') from 05_dji_mini2_clip.stl so it slides
    directly into 01_dji_top_cradle.stl (Raspberry Pi 4B cradle):
    - Inner cavity: DJI Mini 2 fuselage (54.0 x 44.5 mm standard), open bottom sensor gap.
    - Top spine dovetail: neck ±14.479 mm -> outer ±17.700 mm over +4.45 mm height.
    """
    hw = body_w / 2.0        # half-width at upper waist
    hbw = belly_w / 2.0      # half-width at lower belly bevel
    arch_h = 4.0             # gentle dome height of Mini 2 top shell
    waist_y = body_h * 0.62  # height where Mini 2 body is widest
    bevel_y = 6.5            # height where belly side bevel transitions to flat belly

    inner_pts: List[Tuple[float, float]] = [
        # Right bottom snap-lip inner shelf (grips under Mini 2 belly edge)
        (hbw - lip_inward, 0.0),
        (hbw, 0.0),
        # Right lower bevel up to waist
        (hw, bevel_y + 4.0),
        (hw, waist_y),
        # Right upper shoulder curving into domed top roof
        (hw - 1.5, body_h - arch_h - 2.0),
        (hw - 6.0, body_h - 1.2),
        (hw * 0.45, body_h - 0.2),
        (0.0, body_h),
        (-hw * 0.45, body_h - 0.2),
        (-(hw - 6.0), body_h - 1.2),
        (-(hw - 1.5), body_h - arch_h - 2.0),
        # Left waist & lower bevel
        (-hw, waist_y),
        (-hw, bevel_y + 4.0),
        (-hbw, 0.0),
        (-(hbw - lip_inward), 0.0),
    ]

    # Outer contour with EXACT dovetail rail matching 01_dji_top_cradle.stl
    top_y = body_h + spine_thick
    dt_y = top_y + dovetail_h

    outer_pts: List[Tuple[float, float]] = [
        # Left snap-lip lead-in chamfer (for easy snap-on without scratching shell)
        (-(hbw - lip_inward - 1.2), -lip_thick * 0.55),
        (-(hbw - lip_inward + 1.0), -lip_thick),
        (-(hbw + wall * 0.8), -lip_thick),
        (-(hbw + wall), 0.0),
        (-(hw + wall), bevel_y + 3.5),
        (-(hw + wall), waist_y),
        (-(hw + wall - 1.0), body_h - arch_h - 1.0),
        (-(hw - 4.0), top_y),
        # Exact dovetail rail ('ласточкин хвост') for 01_dji_top_cradle.stl
        (-dovetail_neck_hw, top_y),
        (-dovetail_outer_hw, dt_y),
        (dovetail_outer_hw, dt_y),
        (dovetail_neck_hw, top_y),
        # Right upper shoulder down to right snap-lip
        (hw - 4.0, top_y),
        (hw + wall - 1.0, body_h - arch_h - 1.0),
        (hw + wall, waist_y),
        (hw + wall, bevel_y + 3.5),
        (hbw + wall, 0.0),
        (hbw + wall * 0.8, -lip_thick),
        (hbw - lip_inward + 1.0, -lip_thick),
        (hbw - lip_inward - 1.2, -lip_thick * 0.55),
    ]

    poly = inner_pts + outer_pts
    # Ensure CCW orientation
    if _polygon_area_2d(poly) < 0:
        poly.reverse()
    return poly


def extrude_polygon_to_stl(
    poly_2d: List[Tuple[float, float]],
    length_y: float,
    out_path: Path,
) -> dict:
    """Extrude 2D C-profile lying FLAT on the build plate (X-Y plane, Z from 0 to length_y) — zero supports!"""
    tris_2d = _ear_clip_triangulate(poly_2d)
    z0, z1 = 0.0, length_y

    # Shift Y so profile is centered near Y=0 on the print bed
    ys = [p[1] for p in poly_2d]
    y_mid = 0.5 * (min(ys) + max(ys))
    pts_xy = [(x, y - y_mid) for x, y in poly_2d]

    triangles: List[Tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    # Bottom cap (z = 0, normal -Z) & Top cap (z = length_y, normal +Z)
    for i0, i1, i2 in tris_2d:
        x0, y0 = pts_xy[i0]
        x1, y1 = pts_xy[i1]
        x2, y2 = pts_xy[i2]
        # Bottom cap (z0): CW so normal points -Z
        triangles.append((
            np.array([x0, y0, z0]),
            np.array([x2, y2, z0]),
            np.array([x1, y1, z0]),
        ))
        # Top cap (z1): CCW so normal points +Z
        triangles.append((
            np.array([x0, y0, z1]),
            np.array([x1, y1, z1]),
            np.array([x2, y2, z1]),
        ))

    # Side walls (CCW outer edge -> outward normal)
    n = len(pts_xy)
    for i in range(n):
        xa, ya = pts_xy[i]
        xb, yb = pts_xy[(i + 1) % n]
        a0 = np.array([xa, ya, z0])
        b0 = np.array([xb, yb, z0])
        a1 = np.array([xa, ya, z1])
        b1 = np.array([xb, yb, z1])
        triangles.append((a0, b0, b1))
        triangles.append((a0, b1, a1))

    _write_binary_stl(out_path, triangles)

    area_mm2 = abs(_polygon_area_2d(poly_2d))
    vol_cm3 = (area_mm2 * length_y) / 1000.0
    pla_grams = vol_cm3 * 1.24  # PLA density 1.24 g/cm^3 at 100% infill
    xs = [p[0] for p in pts_xy]
    ys_c = [p[1] for p in pts_xy]
    return {
        "file": str(out_path),
        "triangles": len(triangles),
        "outer_width_mm": round(max(xs) - min(xs), 2),
        "outer_depth_mm": round(max(ys_c) - min(ys_c), 2),
        "print_height_z_mm": round(length_y, 2),
        "volume_cm3": round(vol_cm3, 2),
        "est_weight_pla_g": round(pla_grams, 1),
    }


def write_openscad(out_path: Path) -> None:
    scad = """// Parametric DJI Mini 2 / Mini 2 SE / Mavic Mini C-Clip Mount
// All dimensions in millimeters (mm). Adjust body_w / body_h by +-0.5 mm if needed for your printer.

body_w      = 54.0;  // DJI Mini 2 fuselage width at mid-waist (between unfolded arms)
belly_w     = 48.0;  // DJI Mini 2 fuselage width at lower belly bevel
body_h      = 44.5;  // DJI Mini 2 fuselage height (belly plate to top crown)
clip_len    = 26.0;  // Length along fuselage (fits cleanly in ~32 mm gap between front/rear arm hinges)
wall        = 2.6;   // Side spring-arm thickness (2.4-2.8 mm ideal for PETG/PLA snap-fit)
spine_thick = 3.4;   // Top spine thickness
lip_inward  = 5.5;   // Bottom inward snap-hook depth (leaves ~37 mm center gap clear for downward sensors!)
lip_thick   = 2.6;   // Bottom lip thickness
pad_w       = 34.0;  // Flat mounting platform width
pad_h       = 2.4;   // Flat mounting platform extra height
add_slots   = true;  // Zip-tie / M3 mounting holes on the flat pad

hw = body_w / 2;
hbw = belly_w / 2;
arch_h = 4.0;
waist_y = body_h * 0.62;
bevel_y = 6.5;
top_y = body_h + spine_thick;
pad_hw = pad_w / 2;
pad_y = top_y + pad_h;

profile_pts = [
    // Inner contour
    [hbw - lip_inward, 0],
    [hbw, 0],
    [hw, bevel_y + 4.0],
    [hw, waist_y],
    [hw - 1.5, body_h - arch_h - 2.0],
    [hw - 6.0, body_h - 1.2],
    [hw * 0.45, body_h - 0.2],
    [0, body_h],
    [-hw * 0.45, body_h - 0.2],
    [-(hw - 6.0), body_h - 1.2],
    [-(hw - 1.5), body_h - arch_h - 2.0],
    [-hw, waist_y],
    [-hw, bevel_y + 4.0],
    [-hbw, 0],
    [-(hbw - lip_inward), 0],
    // Outer contour
    [-(hbw - lip_inward - 1.2), -lip_thick * 0.55],
    [-(hbw - lip_inward + 1.0), -lip_thick],
    [-(hbw + wall * 0.8), -lip_thick],
    [-(hbw + wall), 0],
    [-(hw + wall), bevel_y + 3.5],
    [-(hw + wall), waist_y],
    [-(hw + wall - 1.0), body_h - arch_h - 1.0],
    [-(hw - 4.0), top_y],
    [-pad_hw - 1.5, top_y],
    [-pad_hw, pad_y],
    [pad_hw, pad_y],
    [pad_hw + 1.5, top_y],
    [hw - 4.0, top_y],
    [hw + wall - 1.0, body_h - arch_h - 1.0],
    [hw + wall, waist_y],
    [hw + wall, bevel_y + 3.5],
    [hbw + wall, 0],
    [hbw + wall * 0.8, -lip_thick],
    [hbw - lip_inward + 1.0, -lip_thick],
    [hbw - lip_inward - 1.2, -lip_thick * 0.55]
];

difference() {
    rotate([90, 0, 0])
        linear_extrude(height = clip_len, center = true)
            polygon(points = profile_pts);

    if (add_slots) {
        // Two M3 mounting holes (20 mm spacing) on the flat pad
        for (sx = [-10, 10]) {
            translate([sx, 0, body_h - 1])
                cylinder(h = spine_thick + pad_h + 4, d = 3.2, $fn = 24);
        }
        // Two zip-tie slots (3.5 x 10 mm)
        for (sy = [-7, 7]) {
            translate([0, sy, body_h + spine_thick / 2])
                cube([pad_w + 4, 3.5, 2.2], center = true);
        }
    }
}
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(scad, encoding="utf-8")


def main() -> None:
    # Exact Z-length = 23.7 mm from 05_dji_mini2_clip.stl so it slides cleanly into 01_dji_top_cradle.stl!
    variants = [
        ("dji_mini2_c_clip_standard.stl", 54.0, 48.0, 44.5, 23.7),
        ("dji_mini2_c_clip_tight.stl", 53.0, 47.0, 43.5, 23.7),
        ("dji_mini2_c_clip_loose_foam.stl", 55.2, 49.2, 45.5, 23.7),
    ]
    for fname, bw, belw, bh, clen in variants:
        poly = _build_c_clip_profile(body_w=bw, belly_w=belw, body_h=bh)
        info = extrude_polygon_to_stl(poly, clen, OUT_DIR / fname)
        print(info)

    scad_path = OUT_DIR / "dji_mini2_c_clip.scad"
    write_openscad(scad_path)
    print(f"OpenSCAD written: {scad_path}")


if __name__ == "__main__":
    main()
