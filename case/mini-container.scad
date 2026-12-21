// Compact "shipping container" case for a Raspberry Pi Zero 2 W with the Waveshare 2.13" e-Paper
// HAT joined by its 8-wire cable instead of being plugged onto the Pi. The screen screws to the
// front wall; the Pi lies flat on the floor behind it with its power socket straight at a window
// in the back wall. 84 x 60 x 48 mm - and it stacks with the other containers.
//
// Render a part:  openscad -D 'part="body"' -o mini-body.stl mini-container.scad
//   part = "body" | "roof" | "door_left" | "door_right" | "all" (preview)
//   -D fan=0   leaves the fan mount off
part = "all";
fan = 30;              // fan on the back wall, above the plugs (0 = none)
$fn = 40;

// ---------- sizes (mm) ----------
L  = 84;       // length
W  = 60;       // width: room between the screen's plug and the wire ends standing on the Pi's pins
Hb = 46;       // body height (roof adds 2) - no screen, so only as deep as the ports and fan need
RT = 2;        // roof thickness
wall = 2;
rec  = 1;      // walls sit this far in from the frame
floor_t = 2.5;
post = 5;      // corner post
rail_b = 4;    // bottom rail
rail_t = 3;    // top rail
door_t = 2.5;
endf = 2;      // door-end frame plate

// ---------- the Pi Zero, lying flat ----------
// Pi coordinates: x from the microSD end (0) to the far end (65), y from the edge with the
// sockets (0) to the GPIO edge (30). The sockets face the back wall and the microSD faces the
// doors - so pi(x, y) lands at case (bx0 + 65 - x, by0 + 30 - y).
board = [65, 30];
bx0 = 6;
by0 = W - rec - wall - 0.5 - board[1];    // socket edge just inside the back wall
stand = 3;                   // standoff height under the board
bz = floor_t + stand;        // board underside
top = bz + 1.4;              // board's top face
holes = [[3.5, 3.5], [61.5, 3.5], [3.5, 26.5], [61.5, 26.5]];
function cx(px) = bx0 + board[0] - px;
function cy(py) = by0 + board[1] - py;
nudge = [0, 0];              // shift every port window [along, up] if your board sits differently
//   [pi coordinate along the edge, width, height]
end_wins  = [];
back_wins = [[47.7, 26, 8],            // power and USB (micro-USB plugs)
             [12.4, 16, 8]];           // mini-HDMI

// ---------- the screen (Waveshare 2.13" e-Paper HAT), on the front wall ----------
hat = [65, 30.5];
hx0 = (L - hat[0]) / 2;      // HAT left edge
hz0 = 9;                     // HAT bottom edge
hat_holes = [[3.5, 3.5], [61.5, 3.5], [3.5, 27], [61.5, 27]];
post_len = 1.8;              // the glass panel's thickness: the HAT's board ends up this far off the wall
slide_gap = 0.4;             // extra air in front of the glass so it slides without scraping
slide_c = 0.3;               // slack round the board in its channels
grip = 2;                    // how far the channels reach over the board's ends
fpc_side = 0;                // the end where the screen's flat orange cable wraps round the board:
                             // 0 = left seen from the front (the usual way up), 1 = right
fpc_room = 2.5;              // air left at that end for the cable's fold
fpc_back = 0.7;              // extra depth in that channel for the cable lying on the back of the board
win = [50, 25];              // screen window (active area is 48.6 x 23.7)
win_dx = 0; win_dz = 0;      // nudge the window if your panel sits off-centre
win_r = 1.5;                 // window corner radius
frame = 2.5;                 // flat border round each group of windows

logo = 1;                    // 1 = "BTC LOTTO" cut through the roof as a vent (the screen fills the front)
logo_y = W / 2;
logo_z = (rail_b + Hb - rail_t) / 2;
logo_s = 1.1;

fan_holes = fan == 25 ? 20 : fan == 40 ? 32 : 24;
fan_x = L / 2;               // the fan sits on the back wall
fan_z = 27.5;                // fan centre height: clear of the plugs below and the roof above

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
function back_c(w) = [cx(w[0]) + nudge[0], top + 1.5 + nudge[1]];
end_top  = 0;
back_x0  = snap_lo(min([for (w = back_wins) back_c(w)[0] - w[1]/2]) - frame);
back_x1  = snap_hi(max([for (w = back_wins) back_c(w)[0] + w[1]/2]) + frame);
back_top = max([for (w = back_wins) back_c(w)[1] + w[2]/2]) + frame;
face = rec - 0.8;            // outside face of the ribs, where the panels sit flush

// ---- stacking, like real containers ----
// Sockets on a 12 mm grid in the roof and under the floor; a loose printed "stacking cone" drops
// into a socket and the next container sits on it (see stack-cone.scad). Because every container
// uses the same grid, they stack straight, staggered like bricks, crosswise, or mixed sizes.
stack = 1;                   // 0 = plain roof and floor, as before
roof_stack = 1;              // 0 = a plain roof (the floor ones are out of sight anyway)
// Three fittings along each long edge, like a real container's corner castings: one at each end
// and one in the middle. A container on top sits straight on, or slid along by L/2 - 6 (36 mm on
// the mini) so its end fitting lands on the middle one below and its middle on the far end.
fit_in = 6;                  // end fittings this far in from the ends
cast = 7;                    // the square 'casting' plate round each roof fitting
sp = 12;                     // grid pitch
sock_d = 4.5;                // socket width at the mouth
sock_h = 1.7;                // socket depth
function stack_xs() = [fit_in, L / 2, L - fit_in];
module socket() { translate([0, 0, -0.01]) cylinder(d1 = sock_d, d2 = sock_d - 0.8, h = sock_h, $fn = 24); }
function stack_ys() = [6, W - 6];
module floor_sockets() { if (stack) for (x = stack_xs(), y = stack_ys()) translate([x, y, 0]) socket(); }
module roof_sockets()  { if (stack && roof_stack) for (x = stack_xs(), y = stack_ys()) translate([x, y, 0]) socket(); }
module roof_bosses(lip_in) {
  if (stack && roof_stack) intersection() {
    for (x = stack_xs(), y = stack_ys()) translate([x, y, RT - 0.01]) cylinder(d = 8, h = 1.5, $fn = 24);
    translate([lip_in, lip_in, 0]) cube([L - door_t - endf - lip_in - 0.3 - lip_in + rec + wall, W - 2*lip_in, 10]);
  }
}

module logo_stacked() {      // the same logo with the coin above the words, to suit the narrow end wall
  translate([17, 8.75]) intersection() { logo_2d(); translate([-30, -12]) square([23.5, 24]); }
  translate([-11.4, -10]) intersection() { logo_2d(); translate([-6.5, -12]) square([40, 24]); }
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
      translate([back_x0, W - rec - 0.01, 0]) cube([back_x1 - back_x0, rec - face + 0.01, back_top]);
      for (yy = [post, W - post]) translate([ax_x, yy, 0]) cylinder(r = kn_r, h = Hb);
      // a flat plaque on the front for the logo (flush with the tops of the ribs)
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
    // power, HDMI and audio in the back wall
    for (w = back_wins) let(c = back_c(w))
      multmatrix([[1, 0, 0, c[0]], [0, 0, -1, W - face], [0, 1, 0, c[1]]]) window(w[1], w[2], rec + wall + 1);
    // screen window (+ a small outside chamfer so it looks set in)
    translate([hx0 + hat[0]/2 + win_dx, -1, hz0 + hat[1]/2 + win_dz]) {
      cube([win[0], 10, win[1]], center = true);
      translate([0, 1 + rec + 0.8, 0]) rotate([90, 0, 0])
        linear_extrude(2.5, scale = [(win[0] + 3)/win[0], (win[1] + 3)/win[1]]) square(win, center = true);
    }
    // vents: slots in the closed end, in the grooves of the corrugation, and in the floor under the Pi
    for (y = [post + 2 + rib_w + (rib_p - rib_w)/2 : rib_p : W - post - 3]) {
      translate([-1, y - 0.8, rail_b + 5]) cube([rec + wall + 2, 1.6, Hb - rail_b - rail_t - 10]);
    }
    for (x = [bx0 + 8 : 7 : bx0 + board[0] - 6])
      translate([x, by0 + 6, -1]) cube([2, 17, floor_t + 2]);
    // fan mount on the back wall: a round grille of upright slots (prints without supports) + 4 screw holes
    if (fan > 0) {
      intersection() {
        for (x = [-fan/2 : 3.5 : fan/2]) translate([fan_x + x - 1, W - rec - wall - 1, fan_z - fan/2]) cube([2, wall + 3, fan]);
        translate([fan_x, W - rec - wall - 1, fan_z]) rotate([-90, 0, 0]) cylinder(d = fan - 3, h = wall + 3);
      }
      for (dx = [-1, 1], dz = [-1, 1])
        translate([fan_x + dx*fan_holes/2, W - rec - wall - 1, fan_z + dz*fan_holes/2]) rotate([-90, 0, 0]) cylinder(d = 3.3, h = wall + 3);
    }
    floor_sockets();
    for (px = [0, L - post], py = [0, W - post], z = [0, Hb - 4]) casting_holes(px, py, z);
  }
}

module inside_parts() {        // added after the hollowing, so nothing cuts them away
  for (h = holes) translate([cx(h[0]), cy(h[1]), floor_t - 0.01]) difference() {
    cylinder(d = 7, h = stand);
    translate([0, 0, -0.5]) cylinder(d = 2.3, h = stand + 1);     // M2.5 self-tapping
  }
  // the screen slides in from the top: an upright channel at each end grips the edges of its board,
  // and the board comes to rest on the solid foot of each channel. Everything stands on the floor,
  // so it prints without supports.
  y0 = rec + wall - 0.01;
  y_front = y0 + post_len + slide_gap;            // front face of the board
  y_back  = y_front + 1.6 + slide_c;              // back face of the board (+ slack)
  for (side = [0, 1]) {
    xe = side ? hx0 + hat[0] + slide_c : hx0 - slide_c;      // the board's edge (+ slack)
    d = side ? -1 : 1;                                        // direction toward the middle of the board
    f = side == fpc_side;                                     // this end has the flat cable folded round it
    out = f ? fpc_room : 0;                                   // so its side wall stands further off,
    yb = y_back + (f ? fpc_back : 0);                         // its slot is deeper,
    xs = xe - d*out;                                          // and nothing stands in front of the board
    // foot: solid up to the bottom edge of the board
    translate([min(xs - d*1.6, xe + d*grip), y0, floor_t - 0.01]) cube([1.6 + grip + out, yb + 1.4 - y0, hz0 - floor_t]);
    translate([0, 0, hz0 - 0.01]) {
      h = hat[1] - 1;
      translate([min(xs - d*1.6, xs), y0, 0]) cube([1.6, yb + 1.4 - y0, h]);                     // side
      if (!f) translate([min(xe, xe + d*grip), y0, 0]) cube([grip, y_front - y0, h]);            // in front of the board
      translate([min(xs, xe + d*grip), yb, 0]) cube([grip + out, 1.4, h]);                       // behind the board
    }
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
    if (stack && roof_stack) for (x = stack_xs(), y = stack_ys())             // a shallow square casting plate
      translate([x - cast/2, y - cast/2, -0.01]) cube([cast, cast, 0.4]);
    // shallow cross grooves on the top face (roof corrugation)
    difference() {
      for (x = [6 : 5 : L - 6]) translate([x, 4, -0.01]) cube([2, W - 8, 0.4]);
      if (logo) translate([L/2 - 33, W/2 - 13.5, -1]) cube([66, 27, 3]);      // a plain pad for the logo
      if (stack && roof_stack) for (x = stack_xs(), y = stack_ys())           // and round each fitting
        translate([x - cast/2 - 1, y - cast/2 - 1, -1]) cube([cast + 2, cast + 2, 3]);
    }
    // the roof vent: the logo cut right through, or plain slots over the Pi
    // (mirrored here: the roof is printed top face down and turned over, which turns the words back round)
    if (logo) translate([L/2, W/2, -1]) linear_extrude(RT + 2) mirror([0, 1, 0]) scale(logo_s) translate([0.4, 0]) logo_2d();
    else for (x = [bx0 + 6 : 5 : bx0 + board[0] - 6]) translate([x + 0.5, W/2 - 4, -1]) cube([1.2, 14, RT + 2]);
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
  color("#a8432a") translate([0, W, Hb + RT]) rotate([180, 0, 0]) roof();     // turned over, as you would by hand
  color("#b5482b") { door(); door_right(); }
  %translate([bx0, by0, bz]) cube([board[0], board[1], 1.4]);          // the Pi
  %translate([hx0, rec + wall + post_len, hz0]) cube([hat[0], 1.6, hat[1]]);   // the screen's board
}
