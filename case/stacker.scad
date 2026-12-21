// Stacking collar for the Dockie "shipping container" cases.
// It drops over the roof of one container and the next container sits in the top of it, with an
// air gap between them (the roof vents and the Pi 3's roof fan still breathe). Nothing on the
// cases changes - no reprints. Prints as it stands, no supports.
//
//   openscad -D 'part="zero-zero"' -o stacker-zero-on-zero.stl stacker.scad
//   parts: zero-zero, zero-on-pi3, pi3-pi3, pi3-on-zero
part = "zero-on-pi3";

ZERO = [112, 48];   // footprint of the Pi Zero container (standard and high-cube)
PI3  = [120, 72];   // footprint of the Pi 3 container
lower = part == "zero-zero" || part == "pi3-on-zero" ? ZERO : PI3;   // the container underneath
upper = part == "zero-zero" || part == "zero-on-pi3" ? ZERO : PI3;   // the container on top

fit  = 0.5;         // total slack round each container
t    = 2.4;         // wall thickness
bead = 2.5;         // how far the seating ridge sticks in
grip = 5.5;         // how far the collar reaches down the lower roof / up the upper base
inset = max(abs(lower[0] - upper[0]), abs(lower[1] - upper[1])) / 2;
gap  = max(14, inset + 5);    // height of the open middle section (the air gap)
win_w = 8; win_pitch = 13;    // vent openings
$fn = 32;

module rect(sz, z, h = 0.01) { translate([-sz[0]/2, -sz[1]/2, z]) cube([sz[0], sz[1], h]); }
function grow(sz, d) = [sz[0] + 2*d, sz[1] + 2*d];

li = grow(lower, fit/2);  ui = grow(upper, fit/2);     // inside sizes
z0 = bead; z1 = gap - bead;                             // the leaning middle section

module solid(d) {    // the outside (d = t) or inside (d = 0) of the whole collar
  hull() { rect(grow(li, d), -grip); rect(grow(li, d), z0); }
  hull() { rect(grow(li, d), z0);    rect(grow(ui, d), z1); }
  hull() { rect(grow(ui, d), z1);    rect(grow(ui, d), gap + grip); }
}
module ridge(sz, z) {   // a ridge all the way round, sloped top and bottom so it prints cleanly
  difference() {
    rect(grow(sz, 0.2), z - bead, 2*bead);
    hull() { rect(sz, z - bead - 0.01); rect(grow(sz, -bead), z); }
    hull() { rect(grow(sz, -bead), z); rect(sz, z + bead + 0.01); }
  }
}
module vents() {     // house-shaped openings: the pointed top needs no support
  h0 = z0 + 1.5; h1 = z1 - 1.5 - win_w/2;
  shape = [[-win_w/2, h0], [win_w/2, h0], [win_w/2, h1], [0, h1 + win_w/2], [-win_w/2, h1]];
  for (ax = [0, 1]) {
    len = min(lower[ax], upper[ax]) - 22;        // keep the corners solid
    n = floor(len / win_pitch);
    for (i = [0 : n - 1]) let(p = (i - (n - 1)/2) * win_pitch)
      rotate([0, 0, ax ? 90 : 0]) translate([p, 0, 0]) rotate([90, 0, 0])
        linear_extrude(max(lower[0], lower[1], upper[0], upper[1]) + 20, center = true) polygon(shape);
  }
}
module cable_gaps() {   // the cases run their power cable out low at each end: leave it a way through
  for (s = [-1, 1]) translate([s * ui[0]/2, 0, gap + 1.2 + grip/2]) cube([12, 12, grip], center = true);
}

difference() {
  union() {
    difference() { solid(t); solid(0); }
    ridge(li, 0);        // sits on the lower roof
    ridge(ui, gap);      // the upper container sits on this
  }
  vents();
  cable_gaps();
}
