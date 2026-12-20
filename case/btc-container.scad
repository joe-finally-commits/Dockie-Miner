// Desktop "shipping container" case for a Pi Zero 2 W + Waveshare 2.13" e-Paper HAT
// (the screen Pwnagotchi uses). Screen looks out through a window in one long side;
// two cargo doors at the back really open on 1.75 mm filament hinge pins; lift-off roof.
// Render a part:  openscad -D 'part="body"' -o body.stl btc-container.scad
//   part = "body" | "roof" | "door_left" | "door_right" | "all" (preview)
part = "all";
$fn = 40;

// ---------- sizes (mm). Ratio matches a real 20 ft ISO container ----------
L  = 112;      // length
W  = 48;       // width
Hb = 50;       // body height (roof adds 2)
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
bz0 = floor_t + 13;          // board bottom edge: 13 mm under it for an angled USB plug
holes = [[3.5,3.5],[61.5,3.5],[3.5,27],[61.5,27]];  // M2.5 holes (Pi Zero = HAT)
post_len = 1.8;              // standoff from wall to HAT face (the glass panel's thickness)
win = [50, 25];              // screen window (active area is 48.6 x 23.7)
win_dx = 0; win_dz = 0;      // nudge the window if your panel sits off-centre
fan = 0;                     // 0 = no fan; 30 (or 25/40) = fan mount on the back wall, behind the Pi
fan_holes = fan == 25 ? 20 : fan == 40 ? 32 : 24;   // screw-hole spacing (30 mm fans: 24 mm)
fan_x = bx0 + board[0]/2;    // fan centre along the container (behind the middle of the Pi)
fan_z = (rail_b + Hb - rail_t)/2;
// Pi Zero ports on the bottom edge, from the SD end: mini-HDMI 12.4, USB 41.4, PWR 54

// ---------- hinges ----------
pin_d = 1.95;                // 1.75 mm filament as the pin
kn_r  = 2.4;                 // knuckle radius
cut_r = 3.1;                 // clearance cut around door knuckles
ax_x  = L - door_t/2;        // hinge axis x
door_z0 = rail_b + 0.3;
door_z1 = Hb - rail_t - 1 - 0.3;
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
module casting(px, py, z) {     // corner casting with an oval hole on each outer face
  translate([px, py, z]) cube([post, post, 4]);
}
module casting_holes(px, py, z) {
  for (o = [[px + post/2, py - 0.01, 0], [px + post/2, py + post - 0.6, 0]])
    translate([o[0] - 1.2, o[1], z + 1.2]) cube([2.4, 0.61, 1.6]);
}

module body() {
  difference() {
    union() {
      // walls + floor (inset by rec)
      translate([rec, rec, 0]) cube([L - rec - door_t, W - 2*rec, Hb]);
      // corner posts
      for (px = [0, L - post], py = [0, W - post]) translate([px, py, 0]) cube([post, post, Hb]);
      // bottom and top side rails
      for (py = [0, W - 3]) {
        translate([0, py, 0]) cube([L - door_t, 3, rail_b]);
        translate([0, py, Hb - rail_t]) cube([L - door_t, 3, rail_t]);
      }
      // closed-end rails
      translate([0, 0, 0]) cube([3, W, rail_b]);
      translate([0, 0, Hb - rail_t]) cube([3, W, rail_t]);
      // door-end sill and header (doors sit between the posts, in front of these)
      translate([L - door_t - endf, 0, 0]) cube([endf + door_t, W, rail_b]);
      translate([L - door_t - endf, 0, Hb - rail_t - 1]) cube([endf + door_t, W, rail_t + 1]);
      // corrugation
      ribs_x(post, L - post, rail_b, Hb - rail_t, rec, -1);
      ribs_x(post, L - post, rail_b, Hb - rail_t, W - rec, +1);
      ribs_end(post, W - post, rail_b, Hb - rail_t);
      // hinge knuckles on the posts (the "post" bands)
      for (yy = [post, W - post]) translate([ax_x, yy, 0]) cylinder(r = kn_r, h = Hb);
      // standoffs for the Pi + HAT stack on the inside of the screen wall
      for (h = holes) translate([bx0 + h[0], rec + wall - 0.01, bz0 + h[1]])
        rotate([-90, 0, 0]) cylinder(d = 6, h = post_len);
    }
    // hollow inside
    translate([rec + wall, rec + wall, floor_t]) cube([L - 2*(rec + wall) - door_t - endf + rec + wall - 0.01, W - 2*(rec + wall), Hb]);
    // door opening through the door-end frame
    translate([L - door_t - endf - 0.5, post + 1.5, rail_b]) cube([endf + 1, W - 2*post - 3, Hb - rail_t - 1 - rail_b]);
    // room for the doors themselves (between the posts)
    translate([L - door_t, post, rail_b]) cube([door_t + 1, W - 2*post, Hb - rail_t - 1 - rail_b]);
    // clear the door knuckles' swing in the door bands, and the hinge pin holes
    for (yy = [post, W - post]) {
      for (b = door_bands) translate([ax_x, yy, b[0] - 0.4]) cylinder(r = cut_r, h = b[1] - b[0] + 0.8);
      translate([ax_x, yy, -1]) cylinder(d = pin_d, h = Hb + 2);
    }
    // screen window (+ a small outside chamfer so it looks set in)
    translate([bx0 + board[0]/2 + win_dx, -1, bz0 + board[1]/2 + win_dz]) {
      cube([win[0], 10, win[1]], center = true);
      translate([0, 1 + rec + 0.8, 0]) rotate([90, 0, 0])
        linear_extrude(2.5, scale = [(win[0] + 3)/win[0], (win[1] + 3)/win[1]]) square(win, center = true);
    }
    // screw holes in the standoffs (M2.5 self-tapping)
    for (h = holes) translate([bx0 + h[0], rec + 0.5, bz0 + h[1]]) rotate([-90, 0, 0]) cylinder(d = 2.2, h = 10);
    // cable notch through the door sill (cable runs out between the doors)
    translate([L - door_t - endf - 1, W/2 - 3.5, floor_t - 0.01]) cube([endf + door_t + 2, 7, rail_b]);
    // vents: slots in the back wall between the ribs, and in the floor under the Pi
    for (x = [post + 6 : 6 : L - post - 8]) if (x > bx0 && x < bx0 + board[0] && (fan == 0 || abs(x + 0.8 - fan_x) > fan/2 + 1))
      translate([x, W - rec - wall - 1, rail_b + 6]) cube([1.6, wall + 3, Hb - rail_b - rail_t - 12]);
    // fan mount: a round grille of upright slots (prints without supports) + 4 screw holes
    if (fan > 0) {
      intersection() {
        for (x = [-fan/2 : 3.5 : fan/2]) translate([fan_x + x - 1, W - rec - wall - 1, fan_z - fan/2]) cube([2, wall + 3, fan]);
        translate([fan_x, W - rec - wall - 1, fan_z]) rotate([-90, 0, 0]) cylinder(d = fan - 3, h = wall + 3);
      }
      for (dx = [-1, 1], dz = [-1, 1])
        translate([fan_x + dx*fan_holes/2, W - rec - wall - 1, fan_z + dz*fan_holes/2]) rotate([-90, 0, 0]) cylinder(d = 3.3, h = wall + 3);
    }
    for (x = [bx0 + 5 : 5 : bx0 + board[0] - 5])
      translate([x, rec + wall + 18, -1]) cube([2, 16, floor_t + 2]);
    // corner castings: oval holes
    for (px = [0, L - post], py = [0, W - post], z = [0, Hb - 4]) casting_holes(px, py, z);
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
    }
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
      for (b = door_bands) {
        translate([ax_x, post, b[0]]) cylinder(r = kn_r, h = b[1] - b[0]);
        translate([L - door_t, post, b[0]]) cube([door_t, slab_off + 0.5, b[1] - b[0]]);
      }
      // two locking bars with cam keepers, and a handle
      for (yb = [post + slab_off + w*0.35, post + slab_off + w*0.75]) {
        translate([L, yb, door_z0 + 1]) cylinder(d = 1.4, h = door_h - 2);
        for (zk = [door_z0 + 1, door_z1 - 3]) translate([L - 0.01, yb - 1.4, zk]) cube([0.9, 2.8, 2]);
      }
      translate([L - 0.01, post + slab_off + w*0.35 - 0.6, door_z0 + door_h*0.45]) cube([1.6, w*0.4 + 1.2, 1.2]);
      // panel stiffener ribs
      for (k = [0.25, 0.5, 0.75]) translate([L - 0.01, post + slab_off + 0.8, door_z0 + door_h*k - 0.4]) cube([0.5, w - 1.6, 0.8]);
    }
    translate([ax_x, post, door_z0 - 1]) cylinder(d = pin_d, h = door_h + 2);
    // half of the cable notch at the bottom of the meeting edge
    translate([L - door_t - 1, W/2 - 3.5, door_z0 - 1]) cube([door_t + 3, 7, 3.2]);
  }
}
module door_right() { translate([0, W, 0]) mirror([0, 1, 0]) door(); }

if (part == "body") body();
else if (part == "roof") roof();
else if (part == "door_left")  translate([-(L - door_t), -post, -door_z0]) door();          // print standing up
else if (part == "door_right") translate([-(L - door_t), -(W - post), -door_z0]) door_right();
else {
  color("#c0502e") body();
  color("#a8432a") translate([0, 0, Hb + RT]) mirror([0, 0, 1]) roof();
  color("#b5482b") { door(); door_right(); }
  %translate([bx0, rec + wall + post_len, bz0]) cube([board[0], 15, board[1]]);
}
