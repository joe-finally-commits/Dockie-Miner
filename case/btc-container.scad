// Desktop "shipping container" case for a Pi Zero 2 W + Waveshare 2.13" e-Paper HAT
// (the screen Pwnagotchi uses). Screen looks out through a window in one long side;
// two cargo doors at the back really open on 1.75 mm filament hinge pins; lift-off roof.
// Render a part:  openscad -D 'part="body"' -o body.stl btc-container.scad
//   part = "body" | "roof" | "door_left" | "door_right" | "sled" | "all" (preview)
// Tall, slide-in version (same roof and doors):
//   openscad -D 'part="body"' -D tall=1 -o body-tall.stl btc-container.scad
//   openscad -D 'part="sled"' -D tall=1 -o sled.stl btc-container.scad
part = "all";
$fn = 40;

// ---------- sizes (mm). Ratio matches a real 20 ft ISO container ----------
L  = 112;      // length
W  = 48;       // width
Hb = 50;       // height of the standard body (roof adds 2)
tall = 0;      // 1 = "high-cube": 12 mm taller, 25 mm under the Pi for straight USB plugs, slide-in sled
extra_h = tall ? 12 : 0;     // extra wall height (the roof is unchanged; the doors are taller to match)
Ht = Hb + extra_h;           // actual body height
RT = 2;        // roof thickness
wall = 2;      // wall thickness
rec  = 1;      // walls sit this far in from the frame (room for corrugation)
floor_t = 2.5;
post = 5;      // corner post size
rail_b = 4;    // bottom rail height
rail_t = 3;    // top rail height
door_t = 2.5;  // door thickness
endf = 2;      // door-end frame plate thickness (doors close against it)

// ---------- the Pi + screen ----------
board = [65, 30.5];          // Pi Zero / HAT outline (x along container, z up)
bx0 = 30;                    // board left edge (x), SD card end
bz0 = floor_t + (tall ? 25 : 13);   // board bottom edge: room under it for the USB plugs
holes = [[3.5,3.5],[61.5,3.5],[3.5,27],[61.5,27]];  // M2.5 holes (Pi Zero = HAT)
post_len = 1.8;              // standoff from wall to HAT face (the glass panel's thickness)
win = [50, 25];              // screen window (active area is 48.6 x 23.7)
win_dx = 0; win_dz = 0;      // nudge the window if your panel sits off-centre
fan = 0;                     // 0 = no fan; 30 (or 25/40) = fan mount on the back wall, behind the Pi
fan_holes = fan == 25 ? 20 : fan == 40 ? 32 : 24;   // screw-hole spacing (30 mm fans: 24 mm)
fan_x = bx0 + board[0]/2;    // fan centre along the container (behind the middle of the Pi)
fan_z = (rail_b + Ht - rail_t)/2;
// slide-in sled (tall version): the Pi + HAT screw onto a plate outside the case; the plate slides
// down two grooves on the inside of the screen wall and the roof rim stops it lifting out
// The plate goes BEHIND the Pi, so the screen sits right up against the window. It slides down
// two channels that stand on the floor and are tied back to the rear wall.
sled_t = 2;                  // plate thickness
sled_x0 = bx0 - 4;           // plate ends (x)
sled_x1 = bx0 + board[0] + 4;
sled_top = bz0 + board[1];   // plate top (just under the roof rim)
slot_c = 0.4;                // clearance in the channels
glass_gap = 0.8;             // air between the screen glass and the inside of the window wall
sled_post = 3;               // standoff between the plate and the back of the Pi
pi_back = rec + wall + glass_gap + post_len + 1.6 + 11 + 1.2;   // back of the Pi (screen, HAT, header, Pi board)
sled_y = pi_back + sled_post;                  // face of the plate that looks at the Pi
// high-cube fan: instead of the back wall, the fan sits on a bracket right behind the plate
fan_depth = 10;              // most 30 mm fans are 10 mm thick (7 mm ones fit too)
fan_gap = 1;                 // gap between the plate and the fan
br_t = 2;                    // bracket plate thickness
br_y = sled_y + sled_t + fan_gap + fan_depth;  // front face of the bracket plate
logo = 1;                    // 1 = "BTC LOTTO" cut through the front as a vent (high-cube only)
logo_side = 1;               // 1 = upright, to the left of the screen; 0 = lying flat under the screen
win_x0 = bx0 + board[0]/2 - win[0]/2;          // left edge of the screen window
logo_x = logo_side ? (post + win_x0 - 1.5)/2 : bx0 + board[0]/2;
logo_z = logo_side ? (rail_b + Ht - rail_t)/2 : floor_t + 13.5;
logo_s = logo_side ? 0.9 : 1;
br_z = bz0 + board[1]/2;     // fan centre height = middle of the Pi
// Pi Zero ports on the bottom edge, from the SD end: mini-HDMI 12.4, USB 41.4, PWR 54

// ---------- hinges ----------
pin_d = 2.1;                 // hole in the frame: a piece of 1.75 mm filament pushes in and stays
door_pin_d = 2.4;            // hole down the door's hinge tube: loose, so the door swings freely
kn_r  = 2.4;                 // knuckle radius
cut_r = 3.1;                 // clearance cut around door knuckles
ax_x  = L - door_t/2;        // hinge axis x
door_z0 = rail_b + 0.3;
door_z1 = Ht - rail_t - 1 - 0.3;      // doors run the full height, on the high-cube too
door_h  = door_z1 - door_z0;
seg = door_h / 5;            // 5 knuckle bands: post, DOOR, post, DOOR, post
door_bands = [[door_z0 + seg, door_z0 + 2*seg], [door_z0 + 3*seg, door_z0 + 4*seg]];
slab_off = cut_r + 0.4;      // door slab starts this far from the axis
gap = 0.4;                   // gap between the two doors

// ======================================================================
module ribs_x(x0, x1, z0, z1, y_face, dir) {   // vertical trapezoid ribs on a long wall
  pitch = 6;
  for (x = [x0 + 2 : pitch : x1 - 3])
    translate([x, y_face, z0])
      linear_extrude(z1 - z0)
        polygon(dir < 0 ? [[0,0],[3.4,0],[2.6,-0.8],[0.8,-0.8]]
                        : [[0,0],[3.4,0],[2.6, 0.8],[0.8, 0.8]]);
}
module ribs_end(y0, y1, z0, z1) {               // ribs on the closed end (x = 0 face)
  pitch = 6;
  for (y = [y0 + 2 : pitch : y1 - 3])
    translate([rec, y, z0]) linear_extrude(z1 - z0)
      polygon([[0,0],[0,3.4],[-0.8,2.6],[-0.8,0.8]]);
}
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
function stack_ys() = [6, W - 6];
module floor_sockets() { if (stack) for (x = stack_xs(), y = stack_ys()) translate([x, y, 0]) socket(); }
module roof_sockets()  { if (stack) for (x = stack_xs(), y = stack_ys()) translate([x, y, 0]) socket(); }
module roof_bosses(lip_in) {   // a little extra thickness behind each roof socket (inside the case)
  if (stack) intersection() {
    for (x = stack_xs(), y = stack_ys()) translate([x, y, RT - 0.01]) cylinder(d = 8, h = 1.5, $fn = 24);
    translate([lip_in, lip_in, 0]) cube([L - door_t - endf - lip_in - 0.3 - lip_in + rec + wall, W - 2*lip_in, 10]);
  }
}

module casting(px, py, z) {     // corner casting with an oval hole on each outer face
  translate([px, py, z]) cube([post, post, 4]);
}
module casting_holes(px, py, z) {
  for (o = [[px + post/2, py - 0.01, 0], [px + post/2, py + post - 0.6, 0]])
    translate([o[0] - 1.2, o[1], z + 1.2]) cube([2.4, 0.61, 1.6]);
}

module body_shell() {
  difference() {
    union() {
      // walls + floor (inset by rec)
      translate([rec, rec, 0]) cube([L - rec - door_t, W - 2*rec, Ht]);
      // corner posts
      for (px = [0, L - post], py = [0, W - post]) translate([px, py, 0]) cube([post, post, Ht]);
      // bottom and top side rails
      for (py = [0, W - 3]) {
        translate([0, py, 0]) cube([L - door_t, 3, rail_b]);
        translate([0, py, Ht - rail_t]) cube([L - door_t, 3, rail_t]);
      }
      // closed-end rails
      translate([0, 0, 0]) cube([3, W, rail_b]);
      translate([0, 0, Ht - rail_t]) cube([3, W, rail_t]);
      // door-end sill and header (doors sit between the posts, in front of these)
      translate([L - door_t - endf, 0, 0]) cube([endf + door_t, W, rail_b]);
      translate([L - door_t - endf, 0, Ht - rail_t - 1]) cube([endf + door_t, W, rail_t + 1]);   // header
      // a flat plaque under the screen for the logo (flush with the tops of the ribs)
      if (tall && logo && !logo_side) translate([logo_x - 30, rec - 0.8, logo_z - 11.5]) cube([60, 1, bz0 + board[1]/2 - win[1]/2 - 1 - (logo_z - 11.5)]);
      if (tall && logo && logo_side) translate([logo_x - 11, rec - 0.8, rail_b + 1]) cube([22, 1, Ht - rail_t - rail_b - 2]);
      // corrugation
      ribs_x(post, L - post, rail_b, Ht - rail_t, rec, -1);
      ribs_x(post, L - post, rail_b, Ht - rail_t, W - rec, +1);
      ribs_end(post, W - post, rail_b, Ht - rail_t);
      // hinge knuckles on the posts (the "post" bands)
      for (yy = [post, W - post]) translate([ax_x, yy, 0]) cylinder(r = kn_r, h = Ht);
    }
    // hollow inside
    translate([rec + wall, rec + wall, floor_t]) cube([L - 2*(rec + wall) - door_t - endf + rec + wall - 0.01, W - 2*(rec + wall), Ht]);
    // door opening through the door-end frame
    translate([L - door_t - endf - 0.5, post + 1.5, rail_b]) cube([endf + 1, W - 2*post - 3, Ht - rail_t - 1 - rail_b]);
    // room for the doors themselves (between the posts)
    translate([L - door_t, post, rail_b]) cube([door_t + 1, W - 2*post, Ht - rail_t - 1 - rail_b]);
    // clear the door knuckles' swing in the door bands, and the hinge pin holes
    for (yy = [post, W - post]) {
      translate([ax_x, yy, door_z0 - 0.3]) cylinder(r = cut_r, h = door_h + 0.6);   // room for the door's hinge tube
      translate([ax_x, yy, -1]) cylinder(d = pin_d, h = Ht + 2);
    }
    // screen window (+ a small outside chamfer so it looks set in)
    translate([bx0 + board[0]/2 + win_dx, -1, bz0 + board[1]/2 + win_dz]) {
      cube([win[0], 10, win[1]], center = true);
      translate([0, 1 + rec + 0.8, 0]) rotate([90, 0, 0])
        linear_extrude(2.5, scale = [(win[0] + 3)/win[0], (win[1] + 3)/win[1]]) square(win, center = true);
    }
    // the logo vent, cut through the plaque under the screen
    if (tall && logo) translate([logo_x, rec + wall + 1, logo_z]) rotate([90, 0, 0]) linear_extrude(wall + rec + 3)
      rotate(logo_side ? 90 : 0) scale(logo_s) translate([0.4, 0]) logo_2d(logo_side ? -90 : 0);
    // screw holes in the standoffs (M2.5 self-tapping)
    // high-cube: a second way out for the power cable, low in the closed end
    if (tall) translate([-1, W/2 - 3.5, floor_t]) cube([rec + wall + 2, 7, 5]);
    // cable notch through the door sill (cable runs out between the doors)
    translate([L - door_t - endf - 1, W/2 - 3.5, floor_t - 0.01]) cube([endf + door_t + 2, 7, rail_b]);
    // vents: slots in the back wall between the ribs, and in the floor under the Pi
    for (x = [post + 6 : 6 : L - post - 8]) if (x > bx0 && x < bx0 + board[0] && (fan == 0 || tall || abs(x + 0.8 - fan_x) > fan/2 + 1))
      translate([x, W - rec - wall - 1, rail_b + 6]) cube([1.6, wall + 3, Ht - rail_b - rail_t - 12]);
    // fan mount: a round grille of upright slots (prints without supports) + 4 screw holes
    if (fan > 0 && !tall) {
      intersection() {
        for (x = [-fan/2 : 3.5 : fan/2]) translate([fan_x + x - 1, W - rec - wall - 1, fan_z - fan/2]) cube([2, wall + 3, fan]);
        translate([fan_x, W - rec - wall - 1, fan_z]) rotate([-90, 0, 0]) cylinder(d = fan - 3, h = wall + 3);
      }
      for (dx = [-1, 1], dz = [-1, 1])
        translate([fan_x + dx*fan_holes/2, W - rec - wall - 1, fan_z + dz*fan_holes/2]) rotate([-90, 0, 0]) cylinder(d = 3.3, h = wall + 3);
    }
    for (x = [bx0 + 5 : 5 : bx0 + board[0] - 5])
      translate([x, rec + wall + 18, -1]) cube([2, (tall && fan > 0) ? br_y - (rec + wall + 18) - 1 : 16, floor_t + 2]);
    floor_sockets();
    // corner castings: oval holes
    for (px = [0, L - post], py = [0, W - post], z = [0, Ht - 4]) casting_holes(px, py, z);
  }
}

// things standing inside the box; added after the hollowing so it can't cut them away
module inside_parts() {
      // standoffs for the Pi + HAT stack on the inside of the screen wall
      if (!tall) for (h = holes) translate([bx0 + h[0], rec + wall - 0.01, bz0 + h[1]])
        rotate([-90, 0, 0]) cylinder(d = 6, h = post_len);
      // channels for the slide-in sled: at each end of the plate, a fin tied to the back wall with
      // a lip in front of the plate and one behind it
      if (tall) for (side = [0, 1]) {
        gx = side == 0 ? sled_x0 - slot_c - 2.5 : sled_x1 + slot_c;      // the fin
        lx = side == 0 ? sled_x0 - slot_c - 0.01 : sled_x1 - 2;          // the lips reach 2 mm over the plate
        y_f = sled_y - slot_c - 1.6;                                      // front lip
        y_b = sled_y + sled_t + slot_c;                                   // back lip
        hh = sled_top + 0.5 - floor_t;
        translate([gx, y_f, floor_t - 0.01]) cube([2.5, W - rec - wall - y_f + 0.01, hh]);
        for (yy = [y_f, y_b]) translate([lx, yy, floor_t - 0.01]) cube([2 + slot_c + 0.01, 1.6, hh]);
      }
      if (tall && fan > 0) difference() {        // fan bracket: a plate standing on the floor
        translate([fan_x - fan/2 - 2, br_y, floor_t - 0.01]) cube([fan + 4, br_t, br_z + fan/2 + 1 - floor_t]);
        intersection() {                         // round grille of upright slots (no supports)
          for (x = [-fan/2 : 3.5 : fan/2]) translate([fan_x + x - 1, br_y - 1, br_z - fan/2]) cube([2, br_t + 2, fan]);
          translate([fan_x, br_y - 1, br_z]) rotate([-90, 0, 0]) cylinder(d = fan - 3, h = br_t + 2);
        }
        for (dx = [-1, 1], dz = [-1, 1])
          translate([fan_x + dx*fan_holes/2, br_y - 1, br_z + dz*fan_holes/2]) rotate([-90, 0, 0]) cylinder(d = 3.3, h = br_t + 2);
        // a gap at the bottom so the cables can pass under it
        translate([fan_x - fan/2 + 1, br_y - 1, floor_t - 0.1]) cube([fan - 2, br_t + 2, 8]);
      }
}

module body() {
  difference() {
    union() { body_shell(); inside_parts(); }
    if (!tall) for (h = holes) translate([bx0 + h[0], rec + 0.5, bz0 + h[1]]) rotate([-90, 0, 0]) cylinder(d = 2.2, h = 10);
  }
}

module roof() {   // printed upside down (this face on the bed = the top)
  lip_in = rec + wall + 0.3;
  difference() {
    union() {
      cube([L, W, RT]);
      // locating rim that drops inside the walls (stops short of the door-end frame)
      translate([lip_in, lip_in, RT]) difference() {
        cube([L - door_t - endf - lip_in - 0.3 - (rec + wall) + rec + wall, W - 2*lip_in, 3]);
        translate([1.2, 1.2, -1]) cube([L - door_t - endf - lip_in - 0.3 - 2.4, W - 2*lip_in - 2.4, 5]);
      }
      roof_bosses(lip_in);
    }
    roof_sockets();
    // shallow cross grooves on the top face (roof corrugation)
    for (x = [6 : 5 : L - 6]) translate([x, 4, -0.01]) cube([2, W - 8, 0.4]);
    // vent slots over the Pi
    for (x = [bx0 + 4 : 5 : bx0 + board[0] - 6]) translate([x + 0.5, W/2 - 1, -1]) cube([1.2, 14, RT + 2]);
    // pin access stays covered: the roof keeps the hinge pins in
  }
}

module door(right = false) {   // modelled closed, in place, for the LEFT (y = post) side
  w = W/2 - gap/2 - post - slab_off;
  difference() {
    union() {
      // slab
      translate([L - door_t, post + slab_off, door_z0]) cube([door_t, w, door_h]);
      // knuckles + bridge in the two door bands
      // one hinge tube the full height of the door: the filament pin drops through the top rail,
      // down the tube and into the sill
      translate([ax_x, post, door_z0]) cylinder(r = kn_r, h = door_h);
      translate([L - door_t, post, door_z0]) cube([door_t, slab_off + 0.5, door_h]);
      // two locking bars with cam keepers, and a handle
      for (yb = [post + slab_off + w*0.35, post + slab_off + w*0.75]) {
        translate([L, yb, door_z0 + 1]) cylinder(d = 1.4, h = door_h - 2);
        for (zk = [door_z0 + 1, door_z1 - 3]) translate([L - 0.01, yb - 1.4, zk]) cube([0.9, 2.8, 2]);
      }
      translate([L - 0.01, post + slab_off + w*0.35 - 0.6, door_z0 + door_h*0.45]) cube([1.6, w*0.4 + 1.2, 1.2]);
      // panel stiffener ribs
      for (k = [0.25, 0.5, 0.75]) translate([L - 0.01, post + slab_off + 0.8, door_z0 + door_h*k - 0.4]) cube([0.5, w - 1.6, 0.8]);
    }
    translate([ax_x, post, door_z0 - 1]) cylinder(d = door_pin_d, h = door_h + 2);
    // half of the cable notch at the bottom of the meeting edge
    translate([L - door_t - 1, W/2 - 3.5, door_z0 - 1]) cube([door_t + 3, 7, 3.2]);
  }
}
module sled() {   // modelled in place; printed lying flat (part="sled")
  difference() {
    union() {
      translate([sled_x0, sled_y, floor_t]) cube([sled_x1 - sled_x0, sled_t, sled_top - floor_t]);
      // 4 standoffs that the back of the Pi sits on
      for (h = holes) translate([bx0 + h[0], sled_y + 0.01, bz0 + h[1]])
        rotate([90, 0, 0]) cylinder(d = 6, h = sled_post);
    }
    // a round opening so the fan blows straight onto the back of the Pi
    translate([fan_x, sled_y - 1, br_z]) rotate([-90, 0, 0]) cylinder(d = 26, h = sled_t + 2);
    // an arch at the bottom for the fan's cable
    translate([fan_x - 7, sled_y - 1, floor_t - 1]) cube([14, sled_t + 2, 9]);
    // M2.5 screw holes right through the standoffs and the plate
    for (h = holes) translate([bx0 + h[0], sled_y - sled_post - 1, bz0 + h[1]]) rotate([-90, 0, 0]) cylinder(d = 2.3, h = sled_post + sled_t + 2);
  }
}

// "BTC LOTTO" and a coin, cut right through the front wall as a vent. Thin upright bars are left
// across the letters so the middles of the B and the Os stay attached (like a stencil).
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

module door_right() { translate([0, W, 0]) mirror([0, 1, 0]) door(); }

if (part == "body") body();
else if (part == "roof") roof();
else if (part == "door_left")  translate([-(L - door_t), -post, -door_z0]) door();          // print standing up
else if (part == "sled") rotate([-90, 0, 0]) translate([-sled_x0, -(sled_y + sled_t), -floor_t]) sled();   // flat, standoffs up
else if (part == "logo") logo_2d();
else if (part == "door_right") translate([-(L - door_t), -(W - post), -door_z0]) door_right();
else {
  color("#c0502e") body();
  color("#a8432a") translate([0, 0, Ht + RT]) mirror([0, 0, 1]) roof();
  if (tall) color("#e0c060") sled();
  color("#b5482b") { door(); door_right(); }
  %translate([bx0, rec + wall + (tall ? glass_gap : post_len), bz0]) cube([board[0], tall ? pi_back - rec - wall - glass_gap : 15, board[1]]);
}
