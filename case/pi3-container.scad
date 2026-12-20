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
W  = 66;       // width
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
board = [85, 56];            // board outline, lying flat on the floor
bx0 = 12;                    // board's port end, measured from the closed end of the container
by0 = (W - board[1]) / 2;    // centred across the width
stand = 4;                   // standoff height under the board (room for solder joints)
bz = floor_t + stand;        // board underside
holes = [[3.5, 3.5], [61.5, 3.5], [3.5, 52.5], [61.5, 52.5]];   // 58 x 49 mm, 3.5 mm in
// Openings are deliberately generous - a few mm of slack beats a port that doesn't line up.
eth_usb = [46, 19];          // Ethernet + both USB stacks, on the board's short edge
eth_dx = 0; eth_dz = 0;      // nudge if needed
side_ports = [58, 13];       // power + HDMI + audio, along the board's long edge
side_dx = 0;
fan_holes = fan == 25 ? 20 : fan == 40 ? 32 : 24;
fan_x = bx0 + board[0] / 2;             // the fan sits in the roof, over the middle of the board
fan_y = W / 2;

// ---------- hinges (same idea as the small case) ----------
pin_d = 1.95;                // 1.75 mm filament as the pin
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
module casting_holes(px, py, z) {
  for (o = [[px + post/2, py - 0.01, 0], [px + post/2, py + post - 0.6, 0]])
    translate([o[0] - 1.2, o[1], z + 1.2]) cube([2.4, 0.61, 1.6]);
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
      for (yy = [post, W - post]) translate([ax_x, yy, 0]) cylinder(r = kn_r, h = Hb);
    }
    // hollow inside
    translate([rec + wall, rec + wall, floor_t])
      cube([L - 2*(rec + wall) - door_t - endf + rec + wall - 0.01, W - 2*(rec + wall), Hb]);
    // door opening and the doors' own space
    translate([L - door_t - endf - 0.5, post + 1.5, rail_b]) cube([endf + 1, W - 2*post - 3, Hb - rail_t - 1 - rail_b]);
    translate([L - door_t, post, rail_b]) cube([door_t + 1, W - 2*post, Hb - rail_t - 1 - rail_b]);
    for (yy = [post, W - post]) {
      for (b = door_bands) translate([ax_x, yy, b[0] - 0.4]) cylinder(r = cut_r, h = b[1] - b[0] + 0.8);
      translate([ax_x, yy, -1]) cylinder(d = pin_d, h = Hb + 2);
    }
    // Ethernet + USB: one opening in the closed end, with a small chamfer outside
    translate([-1, by0 + board[1]/2 + eth_dx, bz + 1.4 + eth_usb[1]/2 + eth_dz]) {
      cube([rec + wall + 3, eth_usb[0], eth_usb[1]], center = true);
      translate([rec + 0.8, 0, 0]) rotate([0, 90, 0])
        linear_extrude(2.5, scale = [(eth_usb[1] + 3)/eth_usb[1], (eth_usb[0] + 3)/eth_usb[0]])
          square([eth_usb[1], eth_usb[0]], center = true);
    }
    // power, HDMI and audio: a slot along the near long side
    translate([bx0 + board[0]/2 + side_dx, rec - 1, bz + 1.4 + side_ports[1]/2]) {
      cube([side_ports[0], wall + 4, side_ports[1]], center = true);
      translate([0, wall + 1.8, 0]) rotate([90, 0, 0])
        linear_extrude(2.5, scale = [(side_ports[0] + 3)/side_ports[0], (side_ports[1] + 3)/side_ports[1]])
          square(side_ports, center = true);
    }
    // (the microSD sticks out of the far edge of the board, into the open bay by the doors,
    // so there's nothing to cut here - open the doors and the card is right there)
    // vents in the back wall, and under the board
    for (x = [post + 8 : 7 : L - post - 10])
      translate([x, W - rec - wall - 1, rail_b + 6]) cube([1.6, wall + 3, Hb - rail_b - rail_t - 11]);
    for (x = [bx0 + 8 : 7 : bx0 + board[0] - 8])
      translate([x, W/2 - 11, -1]) cube([2, 22, floor_t + 2]);
    for (px = [0, L - post], py = [0, W - post], z = [0, Hb - 4]) casting_holes(px, py, z);
  }
}

module inside_parts() {        // added after the hollowing, so nothing cuts them away
  for (h = holes) translate([bx0 + h[0], by0 + h[1], floor_t - 0.01]) difference() {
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
    }
    for (x = [6 : 5 : L - 6]) translate([x, 4, -0.01]) cube([2, W - 8, 0.4]);
    // vent slots over the board
    for (x = [bx0 + 6 : 6 : bx0 + board[0] - 8])
      if (fan == 0 || abs(x + 0.5 - fan_x) > fan/2 + 3)
        translate([x + 0.5, W/2 - 11, -1]) cube([1.4, 22, RT + 2]);
    // the fan hangs under the roof, blowing down on the board: grille + 4 screw holes
    if (fan > 0) {
      intersection() {
        for (x = [-fan/2 : 3.5 : fan/2]) translate([fan_x + x - 1, fan_y - fan/2, -1]) cube([2, fan, RT + 2]);
        translate([fan_x, fan_y, -1]) cylinder(d = fan - 3, h = RT + 2);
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
      for (b = door_bands) {
        translate([ax_x, post, b[0]]) cylinder(r = kn_r, h = b[1] - b[0]);
        translate([L - door_t, post, b[0]]) cube([door_t, slab_off + 0.5, b[1] - b[0]]);
      }
      for (yb = [post + slab_off + w*0.35, post + slab_off + w*0.75]) {
        translate([L, yb, door_z0 + 1]) cylinder(d = 1.4, h = door_h - 2);
        for (zk = [door_z0 + 1, door_z1 - 3]) translate([L - 0.01, yb - 1.4, zk]) cube([0.9, 2.8, 2]);
      }
      translate([L - 0.01, post + slab_off + w*0.35 - 0.6, door_z0 + door_h*0.45]) cube([1.6, w*0.4 + 1.2, 1.2]);
      for (k = [0.2, 0.4, 0.6, 0.8]) translate([L - 0.01, post + slab_off + 0.8, door_z0 + door_h*k - 0.4]) cube([0.5, w - 1.6, 0.8]);
    }
    translate([ax_x, post, door_z0 - 1]) cylinder(d = pin_d, h = door_h + 2);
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
  %translate([bx0 - 2.5, by0 + 2, bz + 1.4]) cube([18, 52, 15.5]);     // Ethernet + USB stacks
}
