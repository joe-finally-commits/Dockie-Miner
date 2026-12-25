// Dockie desk unit for a Raspberry Pi 3B / 3B+ (no screen): the same plain, modern box as
// dockie-unit.scad, sized for the bigger board.
//
// 102 x 65 x 44 mm (the same height as the Pi Zero unit). Rounded corners, a chamfered foot that
// nests in the top of the unit below, a drop-in lid with the logo, long slot vents and a 30 mm fan
// in the right-hand side.
//
//   back:   power, HDMI and audio
//   left:   Ethernet and the four USB sockets
//   right:  the fan, and under it a slot to get the microSD card out (with tweezers)
//   front:  a block of slot vents where the Zero unit has its screen
//
// Render a part:  openscad -D 'part="body"' -o pi3unit-body.stl dockie-unit-pi3.scad
//   part = "body" | "lid" | "all" (preview) | "stack" (two, for a picture) | "pair" (a Zero unit on top)
//   body: print upright, no supports.  lid: print top face down (as exported).
use <dockie-unit.scad>
part = "all";
fan = 30;                    // 0 = no fan mount (the right side gets plain vents instead)
logo = 1;                    // "BTC LOTTO" and the coin, engraved in the lid
$fn = 48;

// ---------- sizes (mm) ----------
X = 102;                     // width
Y = 65;                      // depth
H = 44;                      // height
R = 5;                       // corner radius (seen from above)
wall = 2.4;
floor_t = 2.4;
plinth = 2;                  // the chamfered foot: this much smaller all round at the very bottom
nest = 1;                    // how far a unit sinks into the one below
fit = 0.2;                   // clearance where one unit sits in the next
lid_t = 2;
lid_gap = 0.25;

// ---------- the Pi 3, lying flat ----------
// Positions come from the official Raspberry Pi 3B+ drawing, where x runs from the microSD end (0)
// to the USB/Ethernet end (85) and y from the HDMI edge (0) to the GPIO edge (56). The board lies
// with its HDMI edge to the back wall and its USB/Ethernet end to the left wall, so pi (x, y) lands
// at case (bx0 + 85 - x, by0 + 56 - y).
board = [85, 56];
bx0 = wall + 0.5;                       // the sockets reach 1.5 mm into the left wall
by0 = Y - wall - 0.5 - board[1];        // the audio jack reaches 2 mm into the back wall
stand = 3;
bz = floor_t + stand;                   // board underside
top = bz + 1.4;                         // board's top face
holes = [[3.5, 3.5], [61.5, 3.5], [3.5, 52.5], [61.5, 52.5]];
function cx(px) = bx0 + board[0] - px;
function cy(py) = by0 + board[1] - py;
// To fit the board: tip it about 30 degrees, back edge down, and lower it in a few millimetres to the
// right of where it ends up. Lay it flat on the posts, slide it back (the back windows are wide enough
// for that), then left into the Ethernet and USB windows, and screw it down. Fan last.
//   [pi coordinate along the edge, width, bottom above the board's top face, height]
back_wins = [[10.6, 13,  -2.5, 8],      // power (micro-USB plug)
             [32,   20,  -1.5, 9.5],    // HDMI
             [53.5, 10,  -1,   8]];     // audio jack
left_wins = [[10.25, 16.8, -1, 15.5],   // Ethernet
             [29,    15.8, -1, 18],     // USB (two)
             [47,    15.8, -1, 18]];    // USB (two)
sd_y = 28;                              // the microSD card, under the board at its right-hand end

// ---------- fan (right-hand side wall, beyond the end of the board) ----------
fan_holes = fan == 25 ? 20 : fan == 40 ? 32 : 24;
fan_y = Y / 2;
fan_z = 24;                             // the card slides out underneath it

// ======================================================================
module outline(inset = 0) { offset(r = R - inset) offset(delta = -R) square([X, Y]); }
module slab(z0, z1, inset = 0) { translate([0, 0, z0]) linear_extrude(z1 - z0) outline(inset); }
module taper(z0, i0, z1, i1) {           // a sloped band: inset i0 at z0 to inset i1 at z1
  hull() { slab(z0, z0 + 0.01, i0); slab(z1 - 0.01, z1, i1); }
}
module rounded_box(s, r) {   // a slot or window with rounded corners, cut through its thinnest side
  if (s[0] <= s[1] && s[0] <= s[2])          // through x
    hull() for (b = [r, s[1] - r], c = [r, s[2] - r]) translate([0, b, c]) rotate([0, 90, 0]) cylinder(r = r, h = s[0], $fn = 16);
  else                                       // through y
    hull() for (a = [r, s[0] - r], c = [r, s[2] - r]) translate([a, 0, c]) rotate([-90, 0, 0]) cylinder(r = r, h = s[1], $fn = 16);
}

module shell() {
  difference() {
    union() {
      taper(0, plinth, plinth, 0);                          // the chamfered foot
      slab(plinth, H);
    }
    slab(floor_t, H + 1, wall);                             // hollow
    // the recess round the top that the next unit's foot drops into
    taper(H - nest, plinth - fit, H + 0.01, plinth - nest - fit);
    // back wall: power, HDMI, audio
    for (w = back_wins) translate([cx(w[0]) - w[1]/2, Y - wall - 1, top + w[2]])
      rounded_box([w[1], wall + 2, w[3]], 1.5);
    // left wall: Ethernet and USB
    for (w = left_wins) translate([-1, cy(w[0]) - w[1]/2, top + w[2]])
      rounded_box([wall + 2, w[1], w[3]], 0.8);   // tight corners: the sockets are square
    // front: two columns of slots, in the place and size of the Zero unit's screen window
    for (z = [11.6 : 3.6 : 34], x = [X/2 - 25, X/2 + 1]) translate([x, -1, z]) rounded_box([24, wall + 2, 1.6], 0.8);
    // more vents: high in the back, above the sockets on the left, and in the floor under the board
    for (z = [19.4 : 3.6 : 34], x = [9, X - 49]) translate([x, Y - wall - 1, z]) rounded_box([40, wall + 2, 1.6], 0.8);
    for (z = [28.2 : 3.6 : 36]) translate([-1, 14.5, z]) rounded_box([wall + 2, 36, 1.6], 0.8);
    for (x = [bx0 + 9 : 7 : bx0 + board[0] - 8]) translate([x, by0 + 17, -1]) cube([2, 22, floor_t + 2]);
    // the microSD card comes out through here
    translate([X - wall - 1, cy(sd_y) - 8, floor_t + 0.2]) rounded_box([wall + 2, 16, 5], 1.5);
    // fan in the right-hand side: a round grille of slots and four screw holes
    if (fan > 0) {
      intersection() {
        for (z = [fan_z - fan/2 : 3.6 : fan_z + fan/2]) translate([X - wall - 1, fan_y - fan/2, z - 0.8]) cube([wall + 2, fan, 1.6]);
        translate([X - wall - 1, fan_y, fan_z]) rotate([0, 90, 0]) cylinder(d = fan - 3, h = wall + 2);
      }
      for (dy = [-1, 1], dz = [-1, 1])
        translate([X - wall - 1, fan_y + dy*fan_holes/2, fan_z + dz*fan_holes/2]) rotate([0, 90, 0]) cylinder(d = 3.3, h = wall + 2);
    } else {
      for (z = [11.6 : 3.6 : 34]) translate([X - wall - 1, 14.5, z]) rounded_box([wall + 2, 36, 1.6], 0.8);
    }
  }
}

module inside() {
  // floor posts for the Pi (M2.5 self-tapping)
  for (h = holes) translate([cx(h[0]), cy(h[1]), floor_t - 0.01]) difference() {
    cylinder(d = 6, h = stand);
    translate([0, 0, -0.5]) cylinder(d = 2.3, h = stand + 1);
  }
  // the ledge the lid rests on, sloped underneath so it prints without support
  lz = H - nest - lid_t;
  difference() {
    taper(lz - 1.6, wall, lz, wall + 1.6);
    slab(lz - 2, lz + 1, wall + 1.6);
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
    if (logo) translate([X/2 + 1.5, Y/2 - 3, lid_t - 0.6]) linear_extrude(1) logo_2d();
    // a slot at the back to lift it out by (and let warm air out when it's the top of a stack)
    translate([X/2 - 9, Y - wall - 7, -1]) hull() {
      translate([2, 2, 0]) cylinder(r = 2, h = lid_t + 2, $fn = 20);
      translate([16, 2, 0]) cylinder(r = 2, h = lid_t + 2, $fn = 20);
    }
  }
}

// ---- stand-ins, for pictures and for checking that everything clears ----
module pi3(sd = true) {
  translate([bx0, by0, bz]) linear_extrude(1.4) offset(r = 3) offset(delta = -3) square(board);
  for (py = [29, 47]) translate([bx0 - 2, cy(py) - 7.4, top]) cube([17.5, 14.8, 16]);        // USB
  translate([bx0 - 2, cy(10.25) - 8, top]) cube([21, 16, 13.5]);                              // Ethernet
  translate([cx(10.6) - 4, by0 + board[1] - 6, top]) cube([8, 7, 3]);                         // power
  translate([cx(32) - 7.5, by0 + board[1] - 10, top]) cube([15, 11.8, 6.5]);                  // HDMI
  translate([cx(53.5) - 3.5, by0 + board[1] - 12, top]) cube([7, 12, 6]);                     // audio
  translate([cx(53.5), by0 + board[1], top + 3]) rotate([-90, 0, 0]) cylinder(d = 6, h = 2.5);
  translate([cx(57.9), cy(55), top]) cube([50.8, 5, 8.5]);                                    // GPIO pins
  translate([cx(4.8), cy(39), top]) cube([3.6, 22, 5.5]);                                     // display socket
  translate([cx(29) - 7, cy(32) - 7, top]) cube([14, 14, 2.4]);                               // processor
  if (sd) translate([bx0 + board[0] - 12, cy(sd_y) - 5.5, bz - 1.4]) cube([14.5, 11, 1]);     // microSD card
}
module fan_block() {
  translate([X - wall - 10, fan_y - fan/2, fan_z - fan/2]) cube([10, fan, fan]);
}

module pi3unit(c1 = "#2b2b2e", c2 = "#3a3a3e") {
  color(c1) body();
  color(c2) translate([0, 0, H - nest - lid_t]) lid();
  %pi3();
}

if (part == "body") body();
else if (part == "lid") translate([0, Y, lid_t]) rotate([180, 0, 0]) lid();
else if (part == "stack") for (i = [0 : 1]) translate([0, 0, i * (H - nest)]) pi3unit();
else if (part == "pair") { pi3unit(); translate([(X - 84)/2, (Y - 62)/2, H - nest]) unit(); }
else if (part == "open") { color("#2b2b2e") body(); color("#2e7d4f") pi3(); if (fan > 0) color("#555") fan_block(); }
else if (part == "none") ;
else pi3unit();
