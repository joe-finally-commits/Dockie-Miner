// Desktop "shipping container" case for a Raspberry Pi 3B+ (no screen), with a 30 mm fan in
// the roof blowing down onto the board. Same look as the Pi Zero container (corrugated walls,
// corner castings, hinged cargo doors, lift-off roof), low and wide to suit the bigger board.
//
// Render a part:  openscad -D 'part="body"' -o pi3-body.stl pi3-container.scad
//   part = "body" | "roof" | "door_left" | "door_right" | "all" (preview)
//   -D fan=0   leaves the fan mount off
part = "all";
fan = 30;              // fan size (0 = none). 30 mm uses 24 mm screw spacing, like the small case
$fn = 40;

// ---------- sizes (mm) ----------
L  = 120;      // length
W  = 72;       // width
Hb = 42;       // body height (roof adds 2) - no screen, so only as deep as the ports and fan need
RT = 2;        // roof thickness
wall = 2;
rec  = 1;      // walls sit this far in from the frame
floor_t = 2.5;
post = 5;      // corner post
rail_b = 4;    // bottom rail
rail_t = 3;    // top rail
door_t = 2.5;
endf = 2;      // door-end frame plate

// ---------- the Pi 3B+ ----------
// Positions come from the official Raspberry Pi 3B+ drawing, where x runs from the microSD end
// (0) to the USB/Ethernet end (85) and y from the HDMI edge (0) to the GPIO edge (56).
// The board lies USB/Ethernet end first against the closed end of the container, HDMI edge
// against the back wall - so pi(x, y) lands at case (bx0 + 85 - x, by0 + 56 - y).
board = [85, 56];
bx0 = 7;                     // USB/Ethernet end of the board, from the closed end (the jacks overhang ~2.5)
by0 = (W - board[1]) / 2;    // centred across the width
stand = 4;                   // standoff height under the board (room for solder joints)
bz = floor_t + stand;        // board underside
top = bz + 1.4;              // board's top face
holes = [[3.5, 3.5], [61.5, 3.5], [3.5, 52.5], [61.5, 52.5]];
function cx(px) = bx0 + board[0] - px;
function cy(py) = by0 + board[1] - py;
nudge = [0, 0];              // shift every port window [along, up] if your board sits differently

// Windows are sized for the plugs, not the sockets: moulded plugs are wider than the jacks.
//   [pi coordinate along the edge, width, height]
end_wins  = [[38,    35, 18],          // both USB stacks
             [10.25, 17, 18]];         // Ethernet
back_wins = [[10.6,  13, 13],          // power (micro-USB)
             [32,    23, 13],          // HDMI
             [53.5,  11, 13]];         // audio
win_r = 1.5;                 // window corner radius
frame = 2.5;                 // flat border round each group of windows

logo = 1;                    // 1 = "BTC LOTTO" cut through the front wall as a vent
logo_x = L / 2;
logo_z = (rail_b + Hb - rail_t) / 2;
logo_s = 1.15;

fan_holes = fan == 25 ? 20 : fan == 40 ? 32 : 24;
fan_x = cx(32.5);            // the fan sits in the roof, over the processor
fan_y = W / 2;

// ---------- hinges (same idea as the small case) ----------
pin_d = 2.1;                 // hole in the frame: a piece of 1.75 mm filament pushes in and stays
door_pin_d = 2.4;            // hole down the door's hinge tube: loose, so the door swings freely
kn_r  = 2.4;
cut_r = 3.1;
ax_x  = L - door_t / 2;
door_z0 = rail_b + 0.3;
door_z1 = Hb - rail_t - 1 - 0.3;
door_h  = door_z1 - door_z0;
seg = door_h / 5;
door_bands = [[door_z0 + seg, door_z0 + 2*seg], [door_z0 + 3*seg, door_z0 + 4*seg]];
slab_off = cut_r + 0.4;
gap = 0.4;

// ======================================================================
module ribs_x(x0, x1, z0, z1, y_face, dir) {
  pitch = 6;
  for (x = [x0 + 2 : pitch : x1 - 3])
    translate([x, y_face, z0]) linear_extrude(z1 - z0)
      polygon(dir < 0 ? [[0,0],[3.4,0],[2.6,-0.8],[0.8,-0.8]]
                      : [[0,0],[3.4,0],[2.6, 0.8],[0.8, 0.8]]);
}
module ribs_end(y0, y1, z0, z1) {
  pitch = 6;
  for (y = [y0 + 2 : pitch : y1 - 3])
    translate([rec, y, z0]) linear_extrude(z1 - z0)
      polygon([[0,0],[0,3.4],[-0.8,2.6],[-0.8,0.8]]);
}
// panel edges never leave a hairline sliver of rib beside them
rib0 = post + 2; rib_p = 6; rib_w = 3.4;
function snap_lo(x) = let(k = floor((x - rib0) / rib_p), r = rib0 + k*rib_p)
  (x < r + rib_w || x - (r + rib_w) < 1) ? r : x;
function snap_hi(x) = let(k = floor((x - rib0) / rib_p), r = rib0 + k*rib_p)
  (x < r + rib_w) ? r + rib_w : (r + rib_p - x < 1 ? r + rib_p + rib_w : x);

// one rounded window, cut along +z from z = 0 (the outside face), with a small chamfer
module window(w, h, depth) {
  translate([0, 0, -1]) linear_extrude(depth + 2) offset(r = win_r) square([w - 2*win_r, h - 2*win_r], center = true);
  hull() {
    translate([0, 0, -0.01]) linear_extrude(0.01) offset(r = win_r + 0.7) square([w - 2*win_r, h - 2*win_r], center = true);
    translate([0, 0, 0.7])   linear_extrude(0.01) offset(r = win_r) square([w - 2*win_r, h - 2*win_r], center = true);
  }
}
// window centres, in the wall's own [along, up] coordinates
function end_c(w)  = [cy(w[0]) + nudge[0], top + w[2]/2 - 1.5 + nudge[1]];
function back_c(w) = [cx(w[0]) + nudge[0], top + 3 + nudge[1]];
end_top  = top - 1.5 + max([for (w = end_wins) w[2]]) + frame;
back_x0  = snap_lo(min([for (w = back_wins) back_c(w)[0] - w[1]/2]) - frame);
back_x1  = snap_hi(max([for (w = back_wins) back_c(w)[0] + w[1]/2]) + frame);
back_top = max([for (w = back_wins) back_c(w)[1] + w[2]/2]) + frame;
face = rec - 0.8;            // outside face of the ribs, where the panels sit flush

// ---- stacking, like real containers ----
// Sockets on a 12 mm grid in the roof and under the floor; a loose printed "stacking cone" drops
// into a socket and the next container sits on it (see stack-cone.scad). Because every container
// uses the same grid, they stack straight, staggered like bricks, crosswise, or mixed sizes.
stack = 1;                   // 0 = plain roof and floor, as before
sp = 12;                     // grid pitch
sock_d = 4.5;                // socket width at the mouth
sock_h = 1.7;                // socket depth
function stack_xs() = let(n = floor((L - 16) / sp), x0 = (L - n*sp) / 2) [for (i = [0 : n]) x0 + i*sp];
module socket() { translate([0, 0, -0.01]) cylinder(d1 = sock_d, d2 = sock_d - 0.8, h = sock_h, $fn = 24); }
function stack_ys() = [for (y = [6 : sp : W - 6]) y];
function near_fan(x, y) = fan > 0 && (norm([x - fan_x, y - fan_y]) < fan/2 + 7 || (abs(x - fan_x) < fan/2 + 17 && abs(y - fan_y) < 17));
function on_floor_vent(x, y) = abs(y - W/2) < 14 && x > bx0 + 7 && x < bx0 + board[0] - 3;
module floor_sockets() { if (stack) for (x = stack_xs(), y = stack_ys()) if (!on_floor_vent(x, y)) translate([x, y, 0]) socket(); }
module roof_sockets()  { if (stack) for (x = stack_xs(), y = stack_ys()) if (!near_fan(x, y)) translate([x, y, 0]) socket(); }
module roof_bosses(lip_in) {
  if (stack) intersection() {
    for (x = stack_xs(), y = stack_ys()) if (!near_fan(x, y)) translate([x, y, RT - 0.01]) cylinder(d = 8, h = 1.5, $fn = 24);
    translate([lip_in, lip_in, 0]) cube([L - door_t - endf - lip_in - 0.3 - lip_in + rec + wall, W - 2*lip_in, 10]);
  }
}

module casting_holes(px, py, z) {
  for (o = [[px + post/2, py - 0.01, 0], [px + post/2, py + post - 0.6, 0]])
    translate([o[0] - 1.2, o[1], z + 1.2]) cube([2.4, 0.61, 1.6]);
}

// "BTC LOTTO" and a coin, cut right through the front wall as a vent. Thin bars are left across
// the letters so the middles of the B and the Os stay attached (like a stencil).
module coin_b(f) {      // the Bitcoin B with its two strokes, and a bridge to hold its middles
  difference() {
    union() {
      translate([0.3, 0]) text("B", size = 8.4, font = f, halign = "center", valign = "center");
      for (dx = [-1.3, 1.1], dy = [-5.7, 4.1]) translate([dx - 0.6, dy]) square([1.2, 1.8]);
    }
    translate([0.6 - 0.5, -5]) square([1.0, 10]);
  }
}
module logo_2d(turn = 0) {   // turn = degrees to turn the coin's B back upright when the logo is rotated
  cx = -17;                                  // coin centre
  f = "DejaVu Sans:style=Bold";
  translate([cx, 0]) rotate(turn) coin_b(f);
  difference() {
    union() {
      translate([cx, 0]) difference() { circle(d = 17.5); circle(d = 14.2); }      // the coin's rim
      translate([-6, 1.0]) text("BTC", size = 6.6, font = f, spacing = 1.08);
      translate([-6, -7.6]) text("LOTTO", size = 6.6, font = f, spacing = 1.08);
    }
    // stencil bridges: four across the rim, and one upright through each letter with a middle
    for (a = [45, 135, 225, 315]) translate([cx, 0]) rotate(a) translate([7.9, 0]) square([2.4, 1.3], center = true);
    translate([-2.9 - 0.5, 0.5]) square([1.0, 8]);                                   // B of BTC
    for (x = [4.55, 22.4]) translate([x - 0.5, -8.2]) square([1.0, 8]);              // the two Os
  }
}

module body_shell() {
  difference() {
    union() {
      translate([rec, rec, 0]) cube([L - rec - door_t, W - 2*rec, Hb]);
      for (px = [0, L - post], py = [0, W - post]) translate([px, py, 0]) cube([post, post, Hb]);
      for (py = [0, W - 3]) {
        translate([0, py, 0]) cube([L - door_t, 3, rail_b]);
        translate([0, py, Hb - rail_t]) cube([L - door_t, 3, rail_t]);
      }
      translate([0, 0, 0]) cube([3, W, rail_b]);
      translate([0, 0, Hb - rail_t]) cube([3, W, rail_t]);
      translate([L - door_t - endf, 0, 0]) cube([endf + door_t, W, rail_b]);
      translate([L - door_t - endf, 0, Hb - rail_t - 1]) cube([endf + door_t, W, rail_t + 1]);
      ribs_x(post, L - post, rail_b, Hb - rail_t, rec, -1);
      ribs_x(post, L - post, rail_b, Hb - rail_t, W - rec, +1);
      ribs_end(post, W - post, rail_b, Hb - rail_t);
      // flat panels round the port windows, flush with the corrugation
      translate([face, post, 0]) cube([rec - face + 0.01, W - 2*post, end_top]);
      translate([back_x0, W - rec - 0.01, 0]) cube([back_x1 - back_x0, rec - face + 0.01, back_top]);
      for (yy = [post, W - post]) translate([ax_x, yy, 0]) cylinder(r = kn_r, h = Hb);
      // a flat plaque on the front for the logo (flush with the tops of the ribs)
      if (logo) translate([logo_x - 33, rec - 0.8, logo_z - 13]) cube([66, 1, 26]);
    }
    // hollow inside
    translate([rec + wall, rec + wall, floor_t])
      cube([L - 2*(rec + wall) - door_t - endf + rec + wall - 0.01, W - 2*(rec + wall), Hb]);
    // door opening and the doors' own space
    translate([L - door_t - endf - 0.5, post + 1.5, rail_b]) cube([endf + 1, W - 2*post - 3, Hb - rail_t - 1 - rail_b]);
    translate([L - door_t, post, rail_b]) cube([door_t + 1, W - 2*post, Hb - rail_t - 1 - rail_b]);
    for (yy = [post, W - post]) {
      translate([ax_x, yy, door_z0 - 0.3]) cylinder(r = cut_r, h = door_h + 0.6);   // room for the door's hinge tube
      translate([ax_x, yy, -1]) cylinder(d = pin_d, h = Hb + 2);
    }
    // Ethernet + USB in the closed end
    for (w = end_wins) let(c = end_c(w))
      multmatrix([[0, 0, 1, face], [1, 0, 0, c[0]], [0, 1, 0, c[1]]]) window(w[1], w[2], rec + wall + 1);
    // power, HDMI and audio in the back wall
    for (w = back_wins) let(c = back_c(w))
      multmatrix([[1, 0, 0, c[0]], [0, 0, -1, W - face], [0, 1, 0, c[1]]]) window(w[1], w[2], rec + wall + 1);
    // (the microSD sticks out of the far edge of the board, into the open bay by the doors,
    // so there's nothing to cut here - open the doors and the card is right there)
    // vents: in the front wall, each one sitting in a groove of the corrugation; and under the board
    if (logo) translate([logo_x, rec + wall + 1, logo_z]) rotate([90, 0, 0]) linear_extrude(wall + rec + 3)
      scale(logo_s) translate([0.4, 0]) logo_2d();
    for (x = [rib0 + rib_w + (rib_p - rib_w)/2 : rib_p : L - door_t - endf - 6]) if (!logo || abs(x - logo_x) > 34)
      translate([x - 0.8, -1, rail_b + 5]) cube([1.6, rec + wall + 2, Hb - rail_b - rail_t - 10]);
    for (x = [bx0 + 10 : 7 : bx0 + board[0] - 8])
      translate([x, W/2 - 11, -1]) cube([2, 22, floor_t + 2]);
    floor_sockets();
    for (px = [0, L - post], py = [0, W - post], z = [0, Hb - 4]) casting_holes(px, py, z);
  }
}

module inside_parts() {        // added after the hollowing, so nothing cuts them away
  for (h = holes) translate([cx(h[0]), cy(h[1]), floor_t - 0.01]) difference() {
    cylinder(d = 7, h = stand);
    translate([0, 0, -0.5]) cylinder(d = 2.3, h = stand + 1);     // M2.5 self-tapping
  }
}

module body() { union() { body_shell(); inside_parts(); } }

module roof() {   // printed upside down (this face on the bed = the top)
  lip_in = rec + wall + 0.3;
  difference() {
    union() {
      cube([L, W, RT]);
      translate([lip_in, lip_in, RT]) difference() {
        cube([L - door_t - endf - lip_in - 0.3 - (rec + wall) + rec + wall, W - 2*lip_in, 3]);
        translate([1.2, 1.2, -1]) cube([L - door_t - endf - lip_in - 0.3 - 2.4, W - 2*lip_in - 2.4, 5]);
      }
      roof_bosses(lip_in);
    }
    roof_sockets();
    // roof corrugation, laid out from the fan so the vents land exactly in the grooves,
    // stopping short of a plain round pad round the fan
    difference() {
      for (k = [-30 : 30]) let(x = fan_x + 2.5 + 5*k)
        if (x > 6 && x < L - 6) translate([x - 1, 4, -0.01]) cube([2, W - 8, 0.4]);
      if (fan > 0) translate([fan_x, fan_y, -1]) cylinder(r = fan/2 + 2.5, h = 3);
    }
    // vent slots, three each side of the fan, rounded ends
    for (side = [-1, 1], k = [0 : 2]) let(x = fan_x + side * (fan/2 + 2.5 + 5*k))
      translate([x, fan_y, -1]) hull() for (dy = [-12, 12]) translate([0, dy, 0]) cylinder(d = 1.4, h = RT + 2);
    // the fan hangs under the roof, blowing down on the board:
    // a ring grille (rings + four spokes) and 4 screw holes
    if (fan > 0) {
      g = fan - 4;
      translate([fan_x, fan_y, -1]) difference() {
        cylinder(d = g, h = RT + 2);
        cylinder(d = 6, h = RT + 2);                                    // hub
        for (r = [5.6 : 3.6 : g/2 - 1]) difference() {                  // rings
          cylinder(r = r + 0.8, h = RT + 2); cylinder(r = r - 0.8, h = RT + 2);
        }
        for (a = [45 : 90 : 315]) rotate(a) translate([0, -0.8, 0]) cube([g, 1.6, RT + 2]);   // spokes
      }
      for (dx = [-1, 1], dy = [-1, 1])
        translate([fan_x + dx*fan_holes/2, fan_y + dy*fan_holes/2, -1]) cylinder(d = 3.3, h = RT + 2);
    }
  }
}

module door(right = false) {
  w = W/2 - gap/2 - post - slab_off;
  difference() {
    union() {
      translate([L - door_t, post + slab_off, door_z0]) cube([door_t, w, door_h]);
      // one hinge tube the full height of the door: the filament pin drops through the top rail,
      // down the tube and into the sill
      translate([ax_x, post, door_z0]) cylinder(r = kn_r, h = door_h);
      translate([L - door_t, post, door_z0]) cube([door_t, slab_off + 0.5, door_h]);
      for (yb = [post + slab_off + w*0.35, post + slab_off + w*0.75]) {
        translate([L, yb, door_z0 + 1]) cylinder(d = 1.4, h = door_h - 2);
        for (zk = [door_z0 + 1, door_z1 - 3]) translate([L - 0.01, yb - 1.4, zk]) cube([0.9, 2.8, 2]);
      }
      translate([L - 0.01, post + slab_off + w*0.35 - 0.6, door_z0 + door_h*0.45]) cube([1.6, w*0.4 + 1.2, 1.2]);
      for (k = [0.2, 0.4, 0.6, 0.8]) translate([L - 0.01, post + slab_off + 0.8, door_z0 + door_h*k - 0.4]) cube([0.5, w - 1.6, 0.8]);
    }
    translate([ax_x, post, door_z0 - 1]) cylinder(d = door_pin_d, h = door_h + 2);
    // half of a cable notch where the two doors meet
    translate([L - door_t - 1, W/2 - 4, door_z0 - 1]) cube([door_t + 3, 8, 3.6]);
  }
}
module door_right() { translate([0, W, 0]) mirror([0, 1, 0]) door(); }

if (part == "body") body();
else if (part == "roof") roof();
else if (part == "door_left")  translate([-(L - door_t), -post, -door_z0]) door();
else if (part == "door_right") translate([-(L - door_t), -(W - post), -door_z0]) door_right();
else if (part == "none") ;
else {
  color("#c0502e") body();
  color("#a8432a") translate([0, 0, Hb + RT]) mirror([0, 0, 1]) roof();
  color("#b5482b") { door(); door_right(); }
  %translate([bx0, by0, bz]) cube([board[0], board[1], 1.4]);          // the Pi
  %for (j = [[47, 13.1, 16], [29, 13.1, 16], [10.25, 16, 13.5]])       // USB, USB, Ethernet
    translate([bx0 - 2.5, cy(j[0]) - j[1]/2, top]) cube([21, j[1], j[2]]);
  %for (j = [[10.6, 8, 3], [32, 15, 6.5], [53.5, 6, 6]])               // power, HDMI, audio
    translate([cx(j[0]) - j[1]/2, cy(0) - 6, top]) cube([j[1], 7, j[2]]);
}
