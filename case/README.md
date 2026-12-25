# Bitcoin lottery miner — shipping-container case

Pi Zero 2 W + Waveshare 2.13" e-Paper HAT (the Pwnagotchi screen) in a 112 x 48 x 52 mm 20 ft-container replica.

| File | Print | Notes |
|---|---|---|
| body.stl | upright, as is | no supports; 50 mm bridge over the screen window |
| roof.stl | as is (top face on the bed) | lifts off; its rim locates it and keeps the hinge pins in |
| door_left.stl / door_right.stl | standing upright, use a brim | each door hinges on a pin |

Hinge pins: two 49 mm pieces of **1.75 mm filament**. Each door has one hinge tube down its whole edge: hold the door in place and push the filament down through the hole in the top corner, through the tube and into the sill, before the roof goes on. If a pin is loose in the frame, a dab of glue at the top holds it; don't glue the door.
(Doors printed before 21 Dec 2026 used small interlocking knuckles that didn't work well. The new doors need the new body.)

Mounting: the Pi + HAT stack screws (M2.5 self-tapping, ~16 mm, through the Pi, an 11 mm standoff and the HAT) into four posts on the inside of the window wall, screen facing out. Double-sided foam tape also works.
(Bodies printed before 20 Dec 2026 came out **without** those four posts because of a design bug. Fixed now.)
Power: use a **right-angle (90°) micro-USB** cable; there is 13 mm under the board. The cable runs along the floor and out through the notch under the doors.
Heat: fit a small heatsink (≤ 6 mm tall) on the Pi's chip; vents are in the roof, back wall and floor.

Screen window not lined up with your panel? Change `win_dx` / `win_dz` (mm) in `btc-container.scad` and re-export:
`openscad -D 'part="body"' -o body.stl btc-container.scad`

## Fan version (optional)
`body-fan30.stl` is the same body with a mount for a **30 mm 5V fan** on the back wall, behind
the Pi (round grille + 4 screw holes, 24 mm apart, 3.3 mm). Everything else (roof, doors, pins) is
unchanged, so only the body needs reprinting.

* Fit the fan **inside**, sticker side facing the wall, so it blows hot air **out**. Screws go in
  from the outside, through the wall into the fan (use the screws/nuts that came with the fan).
* Power without soldering: micro-USB OTG adapter (right-angle) in the Pi's middle **USB** port →
  USB-to-2-pin-male cable (e.g. Delock 85401) → fan plug. Red = 5V, black = ground.
* Other fan sizes: `openscad -D 'part="body"' -D fan=25 -o body-fan25.stl btc-container.scad`
  (25 mm fans use 20 mm hole spacing; the back wall fits up to 40 mm).

## High-cube version: slide-in sled, cables out the bottom (recommended)
`body-tall.stl` (or `body-tall-fan30.stl` with a fan) + `sled.stl` + `door-tall_left.stl` / `door-tall_right.stl`. **The same roof fits.**

* 12 mm taller (62 mm), like a real "high-cube" container, with **full-height doors**
  (`door-tall_*.stl`; the standard `door_*.stl` are for the standard body only).
* **25 mm under the Pi**, so ordinary straight micro-USB plugs fit, ports facing down.
* **Slide-in sled (behind the Pi):** screw `sled.stl` onto the **back of the Pi** at the table
  (M2.5 screws through the HAT, the 11 mm standoffs and the Pi into the sled's 4 posts), screen
  facing away from the sled. Then slide the sled down the two channels in the middle of the box:
  the screen ends up right behind the window. The roof's rim stops it lifting out.
* **Logo vent:** a coin and "BTC LOTTO" are cut through the front, upright to the left of the
  screen, letting air in. (`-D logo_side=0` lays it flat under the screen instead; `-D logo=0`
  leaves the front plain.)
* **Fan (body-tall-fan30):** a 30 mm fan sits on a bracket just behind the sled. Screw it on the
  Pi side of the bracket, sticker facing the Pi; it blows through the round hole in the sled onto
  the back of the Pi. Its cable passes through the arch at the bottom of the sled.
* **Hinge pins:** cut them **61 mm** long (the posts are taller).
* The Pi now sits ports-down, so the picture is upside down at first: press **Rotate the screen 180°**
  on Dockie's web page.

Print: body upright, no supports. Sled flat, posts up.
Re-export: `openscad -D 'part="body"' -D tall=1 [-D fan=30] -o body-tall.stl btc-container.scad`
and `openscad -D 'part="sled"' -D tall=1 -o sled.stl btc-container.scad`.

![tall](preview-tall.png)

## Raspberry Pi 3B+ version (no screen, fan in the roof)
`pi3-body.stl`, `pi3-roof.stl`, `pi3-door_left.stl`, `pi3-door_right.stl` - a separate, bigger
container for a **Pi 3B+ running Dockie with no screen** (choose "No screen" when you install).
**120 x 72 x 44 mm** with the roof: low and wide, but still looks like a container.

| File | Print | Notes |
|---|---|---|
| pi3-body.stl | upright, as is | no supports |
| pi3-roof.stl | top face on the bed | lifts off; the fan screws to its underside |
| pi3-door_left.stl / pi3-door_right.stl | standing upright, use a brim | same hinged cargo doors |

* **Logo vent:** a coin and "BTC LOTTO" are cut through the front wall (`-D logo=0` leaves it plain).
* **Board:** the Pi lies flat on 4 posts, 4 mm off the floor, USB/Ethernet end against the closed
  end. Four M2.5 self-tapping screws (~6 mm).
* **Ports:** each socket has its own rounded window, set in a flat panel flush with the corrugation:
  Ethernet + both USB stacks in the closed end; power, HDMI and audio in the back wall. Windows are
  sized for moulded plugs, not just the sockets. The microSD faces the doors: open them and it's
  right there. Positions follow the official Pi 3B+ drawing; if yours are a touch off, shift them
  all with `nudge = [along, up]` in `pi3-container.scad`.
* **Fan:** the same **30 mm 5V fan** as the small case, screwed **under the roof** over the
  processor, sticker side facing down so it blows onto the board. Air leaves through the vents in
  the front wall (each one sits in a groove of the corrugation) and the floor. Plug it straight
  into the Pi's pins: red on pin 4 (5V), black on pin 6 (ground) - no adapter needed. Leave a
  little slack in the lead, because the fan lifts off with the roof.
* **Heatsink:** anything up to ~15 mm tall fits under the fan.
* **Hinge pins:** two **41 mm** pieces of 1.75 mm filament.
* No fan: `openscad -D 'part="roof"' -D fan=0 -o pi3-roof.stl pi3-container.scad`

![pi3](pi3-preview.png)

## Stacking them, like real containers
Every body and roof now has **sockets on a 12 mm grid** - in the roof and under the floor. A loose
printed **stacking cone** (the piece real containers use between their corners) drops into a roof
socket and the next container sits on it. Because all the cases share the grid, they stack:

- straight on top of each other,
- **staggered like bricks** (any multiple of 12 mm along or across),
- crosswise, and mixed sizes (a Pi Zero case sits centred on a Pi 3 case).

![Stacked like bricks](preview-stack-bricks.png)
![Sockets and cones](preview-stack-sockets.png)

| File | What |
|---|---|
| `stack-cones-x8.stl` | eight cones on one plate (four per join is plenty). 3 mm gap between containers |
| `stack-cone-tall.stl` | a 10 mm cone: use four of these on top of a Pi 3 case so its roof fan can breathe |

- To use it on a case you already printed, reprint the **body and roof** (doors and sled are unchanged).
- For a brick bond across two 112 mm Pi Zero cases standing end to end, leave 8 mm between them
  (the mini and Pi 3 cases need no gap - their lengths are whole multiples of 12).
- `-D stack=0` gives the old plain roof and floor.
- Not test-printed yet. If the cones are tight, scale them to 97 % across.

## The mini container (84 x 60 x 48 mm)
`mini-container.scad` - a much smaller case for the Pi Zero 2 W and the 2.13" e-Paper HAT, made
possible by joining the two with the HAT's **8-wire cable** instead of plugging the HAT onto the Pi.
The screen slides into the front wall; the Pi lies flat on the floor behind it, so the power plug
goes straight in through a window in the back. A 30 mm fan mounts on the back wall above the plugs.

![Mini, front](preview-mini-front.png)
![Mini, back](preview-mini-back.png)
![Mini, inside](preview-mini-inside.png)
![Two minis stacked half way over](preview-mini-stack.png)

- **Logo:** the coin and "BTC LOTTO" are cut through the roof as the vent (`-D logo=0` gives plain slots).
- **Stacking (mini):** three small fittings along each long edge of the roof and under the floor,
  one at each end and one in the middle, like a real container's corner castings. Put a stacking
  cone in the roof fittings and the next container sits straight on top, or slid along by 36 mm
  (about half way) so its end sits on the middle fitting below. `-D roof_stack=0` gives a plain roof.
- **Screen:** slides in from the top. An upright channel at each end of the front wall grips the
  ends of the HAT's board, and it comes to rest on the foot of the channels, lined up with the window.
  No screws or glue. The roof stops it lifting out. (`slide_c` in the file if it's tight or loose.)
  The channel at the left end (seen from the front) is open at the front and stands 2.5 mm off, so
  the screen's flat orange cable, which folds round that end of the board, isn't squashed: push the
  board towards the door end as it goes in so it lines up with the window. (`fpc_side=1` swaps ends.)
- **Second print (wider):** the first version was 48 mm deep and the wire ends standing on the Pi's
  pins met the plug on the back of the screen. It is now 60 mm deep, and the roof logo, which came
  out back to front, is the right way round. It still fits the 12 mm stacking grid.
- **Pi:** screws to four posts on the floor.

Print `mini-body.stl`, `mini-roof.stl` (top face down), `mini-door_left.stl`, `mini-door_right.stl`.
Hinge pins: two 45 mm pieces of 1.75 mm filament. Screws: 4 x M2.5 x 5 mm self-tapping (for the Pi).

Wiring (go by the names printed beside the white socket on the HAT - wire colours vary):

| HAT | Pi pin | | HAT | Pi pin |
|---|---|---|---|---|
| VCC | 1 (3.3V) | | CS | 24 (GPIO 8) |
| GND | 6 | | DC | 22 (GPIO 25) |
| DIN | 19 (GPIO 10) | | RST | 11 (GPIO 17) |
| CLK | 23 (GPIO 11) | | BUSY | 18 (GPIO 24) |

![Screen cable to Pi Zero 2 W wiring](zero-screen-wiring.png)

No software change is needed - these are the same pins the HAT uses when plugged on.

**Fan off the same pins (5V fans only):** red to pin 4 (5V), black to pin 6, and move the screen's
GND wire from pin 6 to pin 9 (also ground). The fan runs whenever the Pi is on.

![Screen cable and fan wiring](zero-screen-fan-wiring.png)
Not test-printed yet; the tightest spot is the plug ends of the wires standing on the Pi's pins
under the screen's own header, so fold the wires back toward the fan.

## The desk unit (84 x 62 x 44 mm)
`dockie-unit.scad` - a plain, modern box for the same Pi Zero 2 W + screen-on-a-cable setup as the
mini, made to sit on a desk like a small piece of hi-fi or network kit. Rounded corners, the
screen in the front, every cable out of the back, a 30 mm fan in the right side and vents down
the left. Same wiring and fan wiring as the mini (above).

![Desk unit, front](preview-unit.png)
![Desk unit, back](preview-unit-back.png)
![Three desk units stacked](preview-unit-stack.png)

- **Stacking:** the bottom of each unit has a small 45 degree chamfered foot, and the top of each
  wall has a matching 1 mm recess. Put one unit on another and it drops into place and lines
  itself up, leaving a fine shadow line between them. No pegs, no loose parts. Stack as many as you
  like; the side vents and the fan keep breathing when the lid is covered.
- **Lid:** a plain plate that drops in onto a ledge, sitting level with the recess. The logo is
  engraved in it, and the slot at the back is to lift it out with a fingernail.
- **Screen:** slides in from the top as in the mini, with the same flat-cable room on the left end.
- **Second print:** the first one came out well, but the picture sat about 1.5 mm too far right in the
  window and the slot was tight. The slot is now 1.5 mm further left (`shift`), a little looser
  (`slide_c`) and flared at the top (`flare`). The lid hasn't changed.
- **Pi:** screws to four posts on the floor, sockets to the back.

Print `unit-body.stl` upright (no supports) and `unit-lid.stl` as exported (top face down).
Screws: 4 x M2.5 x 5 mm self-tapping for the Pi, 4 x M3 for a 30 mm fan. `-D fan=0` gives vents
in place of the fan.

## The desk unit for a Pi 3 (102 x 65 x 44 mm)
`dockie-unit-pi3.scad` - the same plain box as the desk unit above, for a **Raspberry Pi 3B or 3B+
with no screen**. Same height, corners, chamfered foot, drop-in logo lid and slot vents.

![Pi 3 desk unit, front](preview-pi3unit-front.png)
![Pi 3 desk unit, back](preview-pi3unit-back.png)
![Lid off, with the board in place](preview-pi3unit-open.png)
![A Pi Zero unit sitting on top](preview-pi3unit-pair.png)

- **Back:** power, HDMI and audio. **Left side:** Ethernet and the four USB sockets.
- **Right side:** a 30 mm fan (24 mm screw spacing), blowing along the board. Under it is a slot for
  getting the microSD card out with tweezers.
- **Front:** a block of slot vents, the size and position of the Zero unit's screen window.
- **Stacking:** Pi 3 units nest on each other like the Zero units do. A Zero unit also sits in the
  recess on top: it is held front to back (about 1.7 mm of play) but can slide sideways.
- **Fitting the board:** tip it about 30 degrees, back edge down, and lower it in a few millimetres
  to the right. Lay it flat on the posts, slide it back so the power, HDMI and audio sockets go into
  their windows, then left so Ethernet and USB do. Four M2.5 self-tapping screws. Fit the fan last
  (M3 screws from outside) and plug it into pins 4 (red) and 6 (black).
- **Printing:** `pi3unit-body.stl` upright, no supports. `pi3unit-lid.stl` as exported, top face down.
- No fan: `openscad -D 'part="body"' -D fan=0 -o pi3unit-body.stl dockie-unit-pi3.scad`

Checked in OpenSCAD: both parts are sound solids, the board with all its sockets clears the box at
every step of fitting it, and the fan, lid and a second unit clear everything. **Not printed yet.**
Socket positions come from the official Pi 3B+ drawing.
