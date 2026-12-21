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

## Stacking them (more than one Dockie)
`stacker.scad` makes a collar that drops over the roof of one container; the next container sits in
the top of it. Nothing on the cases changes, so there is nothing to reprint - one collar per join.

![Three containers stacked](preview-stack.png)

| File | Use |
|---|---|
| `stacker-zero-on-zero.stl` | a Pi Zero container on a Pi Zero container |
| `stacker-zero-on-pi3.stl`  | a Pi Zero container on the (bigger) Pi 3 container |
| `stacker-pi3-on-pi3.stl`   | a Pi 3 container on a Pi 3 container |
| `stacker-pi3-on-zero.stl`  | a Pi 3 container on a Pi Zero container (top-heavy - better the other way up) |

- Print as it stands (wide end down for the mixed ones), no supports. The seating ridges and the
  vent openings are all 45 degree shapes.
- It leaves a 14-17 mm air gap with open vents, so the roof vents and the Pi 3's roof fan still breathe.
- Both ends of the top rim have a gap for the power cable.
- Put the biggest container at the bottom. Fit is 0.25 mm a side (`fit` in the file if yours is tight).
- Not test-printed yet.
