// Stacking cones for the Dockie container cases - the loose pieces that sit between real
// containers. Drop four (or more) into the roof sockets and set the next container on them.
//   part = "cone"   3 mm gap between containers (normal)
//   part = "tall"   10 mm gap: use these on top of a Pi 3 case, so its roof fan can breathe
//   part = "set"    eight cones on one plate
part = "set";
peg_d = 4.0;      // sockets are 4.5 wide at the mouth
peg_h = 1.5;      // sockets are 1.7 deep
$fn = 32;
module cone(gap) {
  cylinder(d1 = peg_d - 0.9, d2 = peg_d, h = peg_h);                          // goes in the roof below
  translate([0, 0, peg_h]) cylinder(d1 = peg_d, d2 = 7.5, h = 1.75);          // sloped underside: prints without support
  translate([0, 0, peg_h + 1.75]) cylinder(d = 7.5, h = gap - 1.75);          // the collar: sets the gap
  translate([0, 0, peg_h + gap]) cylinder(d1 = peg_d, d2 = peg_d - 0.9, h = peg_h);   // goes in the floor above
}
if (part == "cone") cone(3);
else if (part == "tall") cone(10);
else for (i = [0 : 3], j = [0 : 1]) translate([i*11, j*11, 0]) cone(3);
