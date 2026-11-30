// Parametric DJI Mini 2 / Mini 2 SE / Mavic Mini C-Clip Mount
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
