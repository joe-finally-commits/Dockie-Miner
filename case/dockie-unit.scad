// Dockie desk unit: a plain, modern box for a Raspberry Pi Zero 2 W and the Waveshare 2.13"
// e-Paper HAT (joined by its 8-wire cable), sized for a desk and made to stack.
//
// 84 x 62 x 44 mm. Rounded corners, the screen in the front, every cable out of the back, a 30 mm
// fan in the right-hand side and vents along the left. Units nest on top of one another: the bottom
// of each has a chamfered plinth that drops into a shallow recess round the top of the one below,
// so a stack lines itself up and leaves a fine shadow line between units.
//
// Render a part:  openscad -D 'part="body"' -o unit-body.stl dockie-unit.scad
//   part = "body" | "lid" | "all" (preview) | "stack" (three, for a picture)
//   body: print upright, no supports.  lid: print top face down (as exported).
part = "all";
fan = 30;                    // 0 = no fan mount (the right side gets plain vents instead)
logo = 1;                    // "BTC LOTTO" and the coin, engraved in the lid
$fn = 48;

// ---------- sizes (mm) ----------
X = 84;                      // width
Y = 62;                      // depth
H = 44;                      // height
R = 5;                       // corner radius (seen from above)
wall = 2.4;
floor_t = 2.4;
plinth = 2;                  // the chamfered foot: this much smaller all round at the very bottom
nest = 1;                    // how far a unit sinks into the one below
fit = 0.2;                   // clearance where one unit sits in the next
lid_t = 2;
lid_gap = 0.25;

// ---------- the Pi Zero, lying flat, sockets to the back wall ----------
board = [65, 30];
bx0 = 5;                     // towards the left, so the fan on the right is well clear of the Pi and its pin wires
by0 = Y - wall - 0.5 - board[1];
stand = 3;
bz = floor_t + stand;
top = bz + 1.4;
holes = [[3.5, 3.5], [61.5, 3.5], [3.5, 26.5], [61.5, 26.5]];
function cx(px) = bx0 + board[0] - px;          // microSD end towards the right-hand side
function cy(py) = by0 + board[1] - py;
//   [pi coordinate along the socket edge, width, height]
back_wins = [[47.7, 26, 8],                     // power and USB (micro-USB plugs)
             [12.4, 16, 8]];                    // mini-HDMI

// ---------- the screen, sliding into the front wall ----------
hat = [65, 30.5];
shift = -1.5;                // the picture isn't in the middle of the HAT: this centres it in the window
hx0 = (X - hat[0]) / 2 + shift;
hz0 = 7.5;                   // bottom edge of the HAT's board
post_len = 1.8;              // glass thickness: the board sits this far off the wall
slide_gap = 0.4;
slide_c = 0.5;               // play for the board in its slot, at the ends and front to back (was 0.3: tight)
flare = 0.8;                 // the slot opens out by this much over its top 4 mm, to start the board off
grip = 2;
fpc_side = 0;                // the end the flat orange cable folds round: 0 = left seen from the front
fpc_room = 2.5;
fpc_back = 0.7;
win = [50, 25];
win_r = 1.5;

// ---------- fan (right-hand side wall) ----------
fan_holes = fan == 25 ? 20 : fan == 40 ? 32 : 24;
fan_y = 42;                  // clear of the screen, the rounded back corner and the wires on the Pi's pins
fan_z = 24;

// ======================================================================
module outline(inset = 0) { offset(r = R - inset) offset(delta = -R) square([X, Y]); }
module slab(z0, z1, inset = 0) { translate([0, 0, z0]) linear_extrude(z1 - z0) outline(inset); }
module taper(z0, i0, z1, i1) {           // a sloped band: inset i0 at z0 to inset i1 at z1
  hull() { slab(z0, z0 + 0.01, i0); slab(z1 - 0.01, z1, i1); }
}

module shell() {
  difference() {
    union() {
      taper(0, plinth, plinth, 0);                          // the chamfered plinth
      slab(plinth, H);
    }
    slab(floor_t, H + 1, wall);                             // hollow
    // the recess round the top that the next unit's plinth drops into
    // (the same 45 degree slope as the plinth, a little looser), leaving a thin chamfered lip
    taper(H - nest, plinth - fit, H + 0.01, plinth - nest - fit);
    // screen window, with a 45 degree chamfer on the outside
    translate([X/2, 0, hz0 + hat[1]/2]) {
      cube([win[0], 3 * wall, win[1]], center = true);
      hull() {
        translate([0, -0.01, 0]) cube([win[0] + 2.4, 0.02, win[1] + 2.4], center = true);
        translate([0, 1.2, 0]) cube([win[0], 0.02, win[1]], center = true);
      }
    }
    // sockets in the back wall
    for (w = back_wins) translate([cx(w[0]) - w[1]/2, Y - wall - 1, top + 1.5 - w[2]/2])
      rounded_box([w[1], wall + 2, w[2]], 1.5);
    // vents: long horizontal slots in the left side and high in the back; under the Pi in the floor
    for (z = [11 : 3.6 : 34]) translate([-1, 18, z]) rounded_box([wall + 2, 36, 1.6], 0.8);
    for (z = [17 : 3.6 : 34]) translate([22, Y - wall - 1, z]) rounded_box([40, wall + 2, 1.6], 0.8);
    for (x = [bx0 + 8 : 7 : bx0 + board[0] - 6]) translate([x, by0 + 6, -1]) cube([2, 17, floor_t + 2]);
    // fan in the right-hand side: a round grille of slots and four screw holes
    if (fan > 0) {
      intersection() {
        for (z = [fan_z - fan/2 : 3.6 : fan_z + fan/2]) translate([X - wall - 1, fan_y - fan/2, z - 0.8]) cube([wall + 2, fan, 1.6]);
        translate([X - wall - 1, fan_y, fan_z]) rotate([0, 90, 0]) cylinder(d = fan - 3, h = wall + 2);
      }
      for (dy = [-1, 1], dz = [-1, 1])
        translate([X - wall - 1, fan_y + dy*fan_holes/2, fan_z + dz*fan_holes/2]) rotate([0, 90, 0]) cylinder(d = 3.3, h = wall + 2);
    } else {
      for (z = [11 : 3.6 : 34]) translate([X - wall - 1, 18, z]) rounded_box([wall + 2, 36, 1.6], 0.8);
    }
  }
}

module rounded_box(s, r) {   // a slot or window with rounded corners, cut through its thinnest side
  if (s[0] <= s[1] && s[0] <= s[2])          // through x
    hull() for (b = [r, s[1] - r], c = [r, s[2] - r]) translate([0, b, c]) rotate([0, 90, 0]) cylinder(r = r, h = s[0], $fn = 16);
  else                                       // through y
    hull() for (a = [r, s[0] - r], c = [r, s[2] - r]) translate([a, 0, c]) rotate([-90, 0, 0]) cylinder(r = r, h = s[1], $fn = 16);
}

module inside() {
  // floor posts for the Pi (M2.5 self-tapping)
  for (h = holes) translate([cx(h[0]), cy(h[1]), floor_t - 0.01]) difference() {
    cylinder(d = 7, h = stand);
    translate([0, 0, -0.5]) cylinder(d = 2.3, h = stand + 1);
  }
  // the ledge the lid rests on, sloped underneath so it prints without support
  lz = H - nest - lid_t;
  difference() {
    taper(lz - 1.6, wall, lz, wall + 1.6);
    slab(lz - 2, lz + 1, wall + 1.6);
  }
  // screen channels: upright at each end of the window wall, standing on the floor
  y0 = wall - 0.01;
  y_front = y0 + post_len + slide_gap;
  y_back  = y_front + 1.6 + slide_c;
  for (side = [0, 1]) {
    xe = side ? hx0 + hat[0] + slide_c : hx0 - slide_c;
    d = side ? -1 : 1;
    f = side == fpc_side;
    out = f ? fpc_room : 0;
    yb = y_back + (f ? fpc_back : 0);
    xs = xe - d*out;
    translate([min(xs - d*1.6, xe + d*grip), y0, floor_t - 0.01]) cube([1.6 + grip + out, yb + 1.4 - y0, hz0 - floor_t]);
    h = hat[1] - 1;
    translate([0, 0, hz0 - 0.01]) difference() {
      union() {
        translate([min(xs - d*1.6, xs), y0, 0]) cube([1.6, yb + 1.4 - y0, h]);
        if (!f) translate([min(xe, xe + d*grip), y0, 0]) cube([grip, y_front - y0, h]);
        translate([min(xs, xe + d*grip), yb, 0]) cube([grip + out, 1.4, h]);
      }
      hull() {                                   // the flared mouth of the slot
        translate([min(xs, xe + d*(grip + 1)), y_front, h - 4]) cube([grip + 1 + out, yb - y_front, 0.01]);
        translate([min(xs - d*flare, xe + d*(grip + 1)), y_front - flare, h]) cube([grip + 1 + out + flare, yb - y_front + 2*flare, 0.01]);
      }
    }
  }
}

module body() { union() { shell(); inside(); } }

// ---- the lid: a plain plate that drops in onto the ledge, its top level with the recess floor ----
module coin_b(f) {
  difference() {
    union() {
      translate([0.3, 0]) text("B", size = 8.4, font = f, halign = "center", valign = "center");
      for (dx = [-1.3, 1.1], dy = [-5.7, 4.1]) translate([dx - 0.6, dy]) square([1.2, 1.8]);
    }
    translate([0.1, -5]) square([1.0, 10]);
  }
}
module logo_2d() {
  f = "DejaVu Sans:style=Bold";
  translate([-17, 0]) coin_b(f);
  translate([-17, 0]) difference() { circle(d = 17.5); circle(d = 14.2); }
  translate([-6, 1.0]) text("BTC", size = 6.6, font = f, spacing = 1.08);
  translate([-6, -7.6]) text("LOTTO", size = 6.6, font = f, spacing = 1.08);
}
module lid() {                // modelled the right way up; exported turned over for printing
  difference() {
    slab(0, lid_t, wall + lid_gap);
    if (logo) translate([X/2 + 3, Y/2 - 4, lid_t - 0.6]) linear_extrude(1) scale(0.85) logo_2d();
    // a slot at the back to lift it out by (and let warm air out when it's the top of a stack)
    translate([X/2 - 9, Y - wall - 7, -1]) hull() {
      translate([2, 2, 0]) cylinder(r = 2, h = lid_t + 2, $fn = 20);
      translate([16, 2, 0]) cylinder(r = 2, h = lid_t + 2, $fn = 20);
    }
  }
}

module unit(c1 = "#2b2b2e", c2 = "#3a3a3e") {
  color(c1) body();
  color(c2) translate([0, 0, H - nest - lid_t]) lid();
  %translate([bx0, by0, bz]) cube([board[0], board[1], 1.4]);
  %translate([hx0, wall + post_len, hz0]) cube([hat[0], 1.6, hat[1]]);
}

if (part == "body") body();
else if (part == "lid") translate([0, Y, lid_t]) rotate([180, 0, 0]) lid();
else if (part == "stack") for (i = [0 : 2]) translate([0, 0, i * (H - nest)]) unit();
else if (part == "none") ;
else unit();
