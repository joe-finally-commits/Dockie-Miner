# Bitcoin lottery miner — shipping-container case

Pi Zero 2 W + Waveshare 2.13" e-Paper HAT (the Pwnagotchi screen) in a 112 x 48 x 52 mm 20 ft-container replica.

| File | Print | Notes |
|---|---|---|
| body.stl | upright, as is | no supports; 50 mm bridge over the screen window |
| roof.stl | as is (top face on the bed) | lifts off; its rim locates it and keeps the hinge pins in |
| door_left.stl / door_right.stl | standing upright, use a brim | each door hinges on a pin |

Hinge pins: two 49 mm pieces of **1.75 mm filament**, pushed down through each corner post and door knuckles before the roof goes on.

Mounting: the Pi + HAT stack screws (M2.5 self-tapping, ~16 mm, through the Pi, an 11 mm standoff and the HAT) into four posts on the inside of the window wall, screen facing out. Double-sided foam tape also works.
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
