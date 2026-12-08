# Odyssey

![Odyssey](bin/renders/hero.png)

![Left half, three-quarter view](bin/renders/three_quarter_L.png)

![Display window and thumb cluster](bin/renders/closeup_L.png)

![Left half, exploded](bin/renders/exploded_L_labelled.png)

Odyssey is a wireless split keyboard with 37 keys per half: 32 in a curved key well and 5 in a thumb cluster. In
the key well the columns are staggered, curved and tilted towards your hand. Every key takes an MX-style switch in a
hot-swap socket (no soldering of switches) and has its own RGB LED. Each half runs [ZMK](https://zmk.dev), an
open-source keyboard firmware, on a nice!nano controller. It charges through a USB-C port in the back wall and has a
window for an optional 0.91" OLED display. The case is resin-printed and has a palm rest.

3D models of the left half, viewable on GitHub:

- [assembled](bin/case/odyssey_assembled_L.glb)
- [exploded](bin/case/odyssey_exploded_L.glb)

## What you need

Quantities are for the whole keyboard, both halves together. "Open" marks a detail that isn't settled yet.

### Boards to order

Each half has three boards: the key-well board, the thumb board and the controller board. The left and right boards
differ, so you order six designs. See [Order the boards](#order-the-boards).

| Board                            | Qty    | Carries                      | File                                                           |
| -------------------------------- | ------ | ---------------------------- | -------------------------------------------------------------- |
| Key-well board, left and right   | 1 each | the 32 key-well keys         | `bin/pcb/well_L_gerbers.zip`, `well_R_gerbers.zip`             |
| Thumb board, left and right      | 1 each | the 5 thumb keys             | `bin/pcb/thumbs_L_gerbers.zip`, `thumbs_R_gerbers.zip`         |
| Controller board, left and right | 1 each | nice!nano, power, connectors | `bin/pcb/controller_L_gerbers.zip`, `controller_R_gerbers.zip` |

### Parts to print

| Part                                | Qty                  | File                                            |
| ----------------------------------- | -------------------- | ----------------------------------------------- |
| Case                                | 1 per half           | `bin/case/case_L.3mf`, `case_R.3mf`             |
| Palm rest                           | 1 per half           | `bin/case/palm_L.3mf`, `palm_R.3mf`             |
| Case cover                          | 1 per half           | `bin/case/cover_case_L.3mf`, `cover_case_R.3mf` |
| Palm-rest cover                     | 1 per half           | `bin/case/cover_palm_L.3mf`, `cover_palm_R.3mf` |
| Logo plate (instead of the display) | 1 per half, optional | `bin/case/display_plate_L.3mf`, `display_plate_R.3mf` |

### Bill of materials

The flat cables (FFC: flexible flat cable, 1.0 mm pitch) connect the key-well and thumb boards to the controller
board.

| Part                                   | Quantity (whole keyboard, both halves) | Notes                                                                                                                                                  |
| -------------------------------------- | -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| MX-compatible switch                   | 74 (37 per half)                       | 3-pin or 5-pin; open: model                                                                                                                             |
| Keycap                                 | 74: 68 x 1u, 6 x 1.25u                 | MX-stem keycaps; the 1.25u caps go on the three lower thumb keys; open: profile                                                                        |
| Hot-swap socket                        | 74                                     | Kailh-compatible MX hot-swap socket, one per key; open: confirm it fits both the key-well and the thumb footprint                                      |
| RGB LED                                | 74                                     | SK6812MINI-E LED, reverse mount, one per key                                                                                                           |
| Diode                                  | 74                                     | 1N4148W signal diode, SOD-123, one per key                                                                                                             |
| Capacitor                              | 74                                     | 100 nF, 16 V, X7R, 0402, one per key                                                                                                                   |
| Flat-cable connector, 16-pin           | 4                                      | 1.0 mm pitch FFC connector, dual contact, straight through-hole, non-ZIF; key-well board and controller board                                          |
| Flat-cable connector, 10-pin           | 4                                      | same type, 10-pin; thumb board and controller board                                                                                                    |
| Flat-cable connector, 8-pin            | 2 (optional)                           | same type, 8-pin; add-on port on the controller board, not needed for the keyboard or the display                                                      |
| Flat cable, 16-pin                     | 2                                      | 1.0 mm pitch FFC, 150 or 200 mm; key-well board to controller board; open: which length                                                                |
| Flat cable, 10-pin                     | 2                                      | 1.0 mm pitch FFC, 100 or 150 mm; thumb board to controller board; open: which length                                                                   |
| Pin header 2x40, 2.54 mm               | 1 (2 for hand wiring)                  | broken up for the 2x4 display header; all header positions for hand wiring                                                                             |
| JST PH 2-pin socket, vertical          | 4                                      | through-hole; battery and power-switch sockets on the controller board                                                                                 |
| JST PH 2-pin lead, pre-crimped, 200 mm | 2                                      | 26 AWG, single-ended; back-wall power switch to controller board, trimmed to length                                                                    |
| Controller                             | 2                                      | nice!nano v2 (nRF52840)                                                                                                                                |
| Controller socket                      | 2 sets                                 | Pro Micro size sockets for the nice!nano; open: part                                                                                                   |
| Reset button                           | 2                                      | SMD tact switch for the SKQG footprint; open: confirm the part                                                                                         |
| Slide switch, back wall                | 2                                      | SPDT through-hole slide switch, 23.2 mm body; the wall cutout is sized for it                                                                          |
| USB-C panel extender                   | 2                                      | USB-C male-to-female panel-mount extender, 32 x 7 mm plate with two #4-40 holes; open: confirm a source                                                |
| LiPo battery                           | 2                                      | with a JST PH 2.0 plug; at most 6 mm thick and 40 mm wide, for example the 503450 size                                                                 |
| OLED display                           | 2 (optional)                           | 0.91 in 128x32 I2C OLED, SSD1306                                                                                                                       |
| Dupont jumper wire, female-female      | 8 (optional, 4 per display)            | display to controller board; open: length                                                                                                              |
| M3 heat-set insert                     | 16                                     | 5.7 mm long, 4.6 mm outer diameter; take the cover screws; the holes are sized for it (other sizes: [Change the case](#change-the-case))               |
| M3 countersunk screw (ISO 10642)       | 16                                     | bottom covers; open: length                                                                                                                            |
| M3 countersunk screw (ISO 10642)       | 4                                      | palm rest to case; open: length                                                                                                                        |
| M3 hex nut                             | 4                                      | 5.5 mm across flats; palm rest to case                                                                                                                 |
| #4-40 screw and nut                    | 4 each                                 | USB-C extender; open: length (15 mm noted in the design)                                                                                               |

### Tools

- Soldering iron with a fine tip, solder, flux and tweezers
- A heat-set insert tip for the iron, or two-part epoxy
- A 2 mm hex key for the M3 countersunk screws
- Flush cutters
- A multimeter
- A JST PH crimp tool, only if you make your own leads

## Order the boards

Upload each of the six zip files in `bin/pcb/` to JLCPCB as its own design, with these options:

| Board                   | Size             | Material and thickness |
| ----------------------- | ---------------- | ---------------------- |
| Key-well board (L, R)   | 160.6 x 138.6 mm | FR4, 2 layers, 0.6 mm  |
| Thumb board (L, R)      | 58.9 x 61.9 mm   | FR4, 2 layers, 0.6 mm  |
| Controller board (L, R) | 45.1 x 86.1 mm   | FR4, 2 layers, 1.6 mm  |

- Change the thickness to 0.6 mm for the key-well and thumb boards. They are standard FR4, not flex boards. Slots cut
  each board into one island per key, joined by narrow bridges, so it bends to follow the curved key well.
- Any surface finish (lead-free HASL or ENIG) and any colour.
- Order bare boards. There are no assembly files; you solder the parts yourself.
- JLCPCB's minimum of 5 boards per design leaves you spares.

## Print the case

Upload the eight files from [Parts to print](#parts-to-print) to a resin (SLA) printing service such as JLC3DP: one
each of `case`, `palm`, `cover_case` and `cover_palm`, left and right. If you don't fit displays, add the logo plates.

- Material: a tough or ABS-like resin in black or grey, for example JLC3DP black resin. Standard brittle resin cracks
  at the clips, hooks and screw posts. White and clear resins turn yellow in UV light.
- Scale 100 %. Ask for supports on the hidden faces only (inside and underneath), not on the top.
- To check the fit before you print both halves, order the left set first.
- Resin parts can distort up to 0.2 mm in the 3 to 7 days after printing. Wait before you fit the covers. If a cover
  is tight, sand its edge; do not rescale the part.

## Flash the firmware

Flash each nice!nano before you close the case, while you can reach the reset button on the controller board. The
files are in `bin/firmware/`:

| File                                              | Goes on                                               |
| ------------------------------------------------- | ----------------------------------------------------- |
| `odyssey-settings_reset.uf2`                      | both halves, first (clears old settings and pairings) |
| `odyssey-left.uf2`                                | left half                                             |
| `odyssey-right.uf2`                               | right half                                            |
| `odyssey-left_oled.uf2`, `odyssey-right_oled.uf2` | instead of the two above, if you fit displays         |

To flash a half, connect it over USB and double-tap its reset button. A drive called `NICENANO` appears. Copy the
`.uf2` file onto it. The half restarts when the copy is done.

1. Flash `odyssey-settings_reset.uf2` to both halves.
2. Flash the left file to the left half and the right file to the right half.
3. Reset both halves at the same time. The right half pairs with the left half on its own.
4. Pair your computer with the Bluetooth device "Odyssey".

The left half connects to the computer. The right half connects only to the left half.

Once the case is closed, use keys instead of the reset button. Hold the top inner key of the right half (the Mod key)
and press the inner key of the second row, on the half you want to flash. Both halves must be on and connected to each
other.

To change the keymap or the display, see [Change the keymap](#change-the-keymap) and
[Display options](#display-options).

## Assemble

Do each step for both halves.

1. Solder the key-well and thumb boards. Each key gets a hot-swap socket, an LED, a diode and a capacitor. The marks
   printed on the board show which way round they go: a bar for the diode's cathode (the end with the stripe) and a
   corner for the LED's cut corner. Solder the flat-cable connector. Its legs come through the top of the board: cut
   them to about 1 mm, or the case will not fit.
2. Solder the controller board: the nice!nano socket, the reset button, the two JST sockets J7 (battery) and J8 (power
   switch), and the 16-pin J3 and 10-pin J5 flat-cable connectors. Leave the slide switch place marked `PWR` empty: the
   back-wall switch does that job. If you fit the display, add a 2x4 header on J2. Put the nice!nano in its socket and
   [flash it](#flash-the-firmware).
3. Press the M3 inserts into the 4 posts in the case and the 4 posts in the palm rest. Set the iron to its lowest
   setting (about 200 °C) and press slowly: resin softens fast. Epoxy works too.
4. Lay the key-well and thumb boards into the case from below. The bridges bend so each key island sits under its
   key opening. Put the key-well board in back end first, then snap its front edge over the clips.
   The thumb board has two clips in front and two stiff hooks at its back corners. Slide its lower row (three keys)
   forward onto the clips. Gently squeeze the two rows together, with the narrow bridge between them bowed down toward
   you; forced flat, it can crack. Push the back corners up past the hooks and let go: the board springs back over them.
   Push the switches in from the top, through the case and into the sockets. Hold the board from behind as you press.
5. Optional: fit the display. The glass goes up into the window in the flat shelf next to the inner keys, with the
   module board in the pocket under it. Wire the module to controller header J2 with four jumpers: GND to pin 2,
   VCC to pin 3, SDA to pin 7, SCL to pin 6. Pin 1 has the square pad and a printed "1". Go by the labels on the module.
   No display? Glue the logo plate, `bin/case/display_plate_L.3mf` or `_R.3mf`, into the window from below instead.
6. Push the USB-C extender through the slot in the back wall. Fix it with the two #4-40 screws from outside, nuts on
   the inside.
7. Put the back-wall power switch in its recess on the inside of the back wall, lever through the slot. Solder the
   pre-crimped lead to it and plug it into controller J8 (pin 1, marked `+`, is battery +).
8. Lay the battery in the slot on the case cover, under the rails.
9. Slide the controller board into the rails on the case cover from the back, over the battery. Check the battery
   plug's polarity before you plug it into J7: pin 1 is battery +, and JST battery plugs are not all wired the same
   way. Plug the USB-C extender's cable into the nice!nano.
10. Connect the flat cables: key-well board to controller J3 (16-pin), thumb board to controller J5 (10-pin).
    Read [Which way round the flat cables go](#which-way-round-the-flat-cables-go) first: a cable the wrong way round
    sends power to the wrong pins.
11. Bolt the palm rest to the case with 2 M3 countersunk screws, nuts in the pockets from below. Screw on both
    covers with 4 M3 countersunk screws each.
12. Fit the keycaps. The three 1.25u caps go on the lower thumb row (the row nearest you).

### Which way round the flat cables go

Each signal must meet the same signal at the other end: LED data to LED data, ground to ground, power to power. Either
face of the cable can be up, because the connectors have contacts on both sides. What matters is which end of one
connector meets which end of the other.

Every connector has a square pad and a printed "1" at pin 1. **Pin 1 is LED data on every board, so pin 1 goes to pin
1.** Pin 2 is ground and pin 3 is power.

Directions below are for the boards mounted in the case, seen from above.

- **Thumb cable:** runs straight from the controller to the thumb board. Do not twist it.
- **Key-well cable:** turns a corner, and a fold can swap its edges. Mark one edge with a pen. Put the marked edge at
  pin 1 of both connectors: the back end of J3, and the outer end of the key-well connector (the little-finger side).

Before you connect the battery or USB, use a multimeter to check that pins 1, 2 and 3 of each connector reach pins 1, 2
and 3 of the other. If they don't, the cable is reversed: turn one end over and check again.
[`firmware/CROSSCHECK.md`](firmware/CROSSCHECK.md) lists every pin.

To wire by hand instead of using flat cables, use the 2.54 mm headers next to the connectors. Connect pin 1 to pin 1,
pin 2 to pin 2, and so on.

## Test

1. Open a key tester on your computer and press every key on each half. The inner column and the two Fn keys type
   nothing (see [Usage](#usage)). If you tapped Kp, tap it again. A dead row or column usually means a flat cable that
   is not fully seated.
2. Unplug USB. The right half must still type through the left, and both halves must work on battery.
3. All 37 LEDs on each half light up at start. If they stop at one key, check that key's LED. The LEDs of a
   half switch off after 30 seconds idle. The right half counts only its own keys.
4. With displays: each half shows its status. Left: connection, battery, layer. Right: battery and link to the
   left half.
5. Your computer shows the battery level. The keyboard sends that of both halves, but many computers show only the left
   one. If you paired before updating the firmware, pair again.

## Usage

Each table shows one half from above; the first column of the left table and the last column of the right table are
the outer column.

Base layer, left half:

| Row            | Outer |     |      |      |       |     | Inner    |
| -------------- | ----- | --- | ---- | ---- | ----- | --- | -------- |
| 1 (number row) | =     | 1   | 2    | 3    | 4     | 5   | Kp layer |
| 2              | Tab   | Q   | W    | E    | R     | T   | (free)   |
| 3 (home row)   | Esc   | A   | S    | D    | F     | G   | (free)   |
| 4              | Shift | Z   | X    | C    | V     | B   |          |
| 5 (bottom row) | Fn    | `   | Caps | Left | Right |     |          |

Base layer, right half:

| Row            | Inner     |     |     |      |     |     | Outer |
| -------------- | --------- | --- | --- | ---- | --- | --- | ----- |
| 1 (number row) | Mod layer | 6   | 7   | 8    | 9   | 0   | -     |
| 2              | (free)    | Y   | U   | I    | O   | P   | \     |
| 3 (home row)   | (free)    | H   | J   | K    | L   | ;   | '     |
| 4              |           | N   | M   | ,    | .   | /   | Shift |
| 5 (bottom row) |           |     | Up  | Down | [   | ]   | Fn    |

Thumb keys (the upper row is the one furthest from you, outer means nearest the key well):

| Key               | Left half | Right half              |
| ----------------- | --------- | ----------------------- |
| upper row, outer  | Ctrl      | Ctrl                    |
| upper row, inner  | Alt       | GUI (Windows / Cmd key) |
| lower row, outer  | Backspace | Space                   |
| lower row, middle | Delete    | Enter                   |
| lower row, inner  | Home      | Page Up                 |

A layer gives the keys another set of functions:

| Layer | How to reach it                                               | Contents                        |
| ----- | ------------------------------------------------------------- | ------------------------------- |
| Kp    | tap the top inner key of the left half; tap it again to leave | number pad on the right half    |
| Fn    | hold the bottom outer key of either half                      | F1 to F12 on the number row     |
| Mod   | hold the top inner key of the right half                      | Bluetooth, lighting, bootloader |

Kp layer, right half (Space types 0; the other keys stay as on the base layer):

| Row | Inner     |     |          |      |     |       | Outer |
| --- | --------- | --- | -------- | ---- | --- | ----- | ----- |
| 1   | Mod layer | 6   | Num Lock | =    | /   | *     | -     |
| 2   | (free)    | Y   | 7        | 8    | 9   | -     | \     |
| 3   | (free)    | H   | 4        | 5    | 6   | +     | '     |
| 4   |           | N   | 1        | 2    | 3   | Enter | Shift |
| 5   |           |     | Up       | Down | .   | ]     | Fn    |

The number pad types digits only while Num Lock is on. On Windows and Linux, with Num Lock off, 1 is End and 3 is Page
Down.

Mod layer (hold the Mod key, then press):

| Key                                    | What it does                                                          |
| -------------------------------------- | --------------------------------------------------------------------- |
| 1, 2, 3, 4, 5                          | choose Bluetooth computer 1 to 5                                      |
| GUI                                    | forget the pairing of the current Bluetooth computer                  |
| Space                                  | lighting on / off                                                     |
| Enter                                  | next lighting effect                                                  |
| Up, Down                               | brightness up, down (capped at 35 % to save the battery)              |
| inner key of row 2, left or right half | bootloader: that half restarts, ready to [flash](#flash-the-firmware) |
| V                                      | type the firmware version                                             |
| Esc                                    | unlock ZMK Studio                                                     |

To pair another computer, choose a free number and pair with "Odyssey" on that computer.

### Change the keymap

Edit `firmware/config/odyssey.keymap`: each layer is drawn like the keyboard, and the comment at the top explains the
bindings. Key names are in the [ZMK documentation](https://zmk.dev/docs/keymaps/list-of-keycodes). Then build the
firmware and flash the left half (the keymap runs there):

- On GitHub: fork this repository, edit the keymap and push. The "Odyssey firmware" workflow in GitHub Actions builds
  the five files. Download them from the run's page; they are named `odyssey_left`, `odyssey_right` and so on.
- On your computer, with Docker or Podman: run `make` in `firmware/`. The files go to `bin/firmware/`.

ZMK Studio (a keymap editor that works over USB) is built into the left half, so you can also change keys without
building: connect the left half over USB, open ZMK Studio and, when it asks, hold the Mod key and press Esc.

### Display options

For these you build the firmware yourself.

- Flip turns the picture upside down. In `firmware/build.yaml`, add `odyssey_oled_flip` after `odyssey_oled`, then
  build on GitHub.
- Portrait turns the picture by a quarter, so that its lines run across the short side of the window. Add
  `CONFIG_ODYSSEY_OLED_PORTRAIT=y` to `firmware/config/odyssey_left.conf` and `odyssey_right.conf`. Then build on GitHub
  or run `make oled` in `firmware/`.
- Boot logo: each display shows the Odyssey logo for 2 seconds at start. To change the time, set
  `CONFIG_ODYSSEY_BOOT_LOGO_MS=2000` (milliseconds) in the same two files. `CONFIG_ODYSSEY_BOOT_LOGO=n` turns it off.

`make variants` in `firmware/` builds four common choices on your computer: the left half flipped, portrait for the
left and for the right half, and the right half in flipped portrait.

## Change the case

The case is generated from the settings in `odyssey.toml`. These are the ones you are most likely to change (lengths in
mm):

| Setting                                          | Default        | Description                                                                      |
| ------------------------------------------------ | -------------- | -------------------------------------------------------------------------------- |
| `insert_diameter`, `insert_length`               | 4.6, 5.7       | Size of your heat-set inserts                                                    |
| `rim_side`, `rim_front`, `rim_back`, `rim_thumb` | 4.5, 3, 5, 2.5 | Height of the case edges around the keys                                         |
| `side_lift`                                      | 2              | How much the left and right sides are raised, to hide more of the switches       |
| `format` (under `[output]`)                      | `"3mf"`        | `"stl"` also writes STL files                                                    |
| `display_window`                                 | true           | `false` leaves out the display window                                            |
| `key_clearance`                                  | 1.0            | Gap around each keycap                                                           |
| `palm_length`                                    | 85             | How far the palm rest reaches in front of the keys                               |
| `palm_apex_height`, `palm_front_height`          | 30, 18         | Palm rest height at its highest point and at its front edge                      |
| `usb_cable_bend_radius`                          | 10             | Room for the USB cable behind the controller board; raise it for a stiffer cable |

The build runs on Linux. It needs Python 3.14 and [Flatpak](https://flatpak.org), which installs Blender:

```sh
python3.14 -m venv .venv
.venv/bin/pip install -r requirements.txt
flatpak install flathub org.blender.Blender
.venv/bin/python -m odyssey build case
```

The new parts go to `bin/case/`. The build takes about 5 minutes and up to 10 GB of memory. With `--low-memory` (Linux
with systemd only), a build that needs more is stopped before it can freeze your computer. The comments in
[`odyssey.toml`](odyssey.toml) explain all the settings.

## How the code is organised

`.venv/bin/python -m odyssey build all` makes everything in `bin/`, in this order:

| Step       | What it does                                                        | Code                                 |
| ---------- | ------------------------------------------------------------------- | ------------------------------------ |
| `case`     | computes the case's shape, checks it and writes the files to print  | `case/generator/`, `case/checks/`    |
| `pcb`      | makes the circuit boards in KiCad, with their copper tracks         | `pcb/well/`, `thumbs/`, `controller/`|
| `firmware` | compiles the ZMK firmware in a container                            | `firmware/`                          |
| `renders`  | makes the pictures at the top of this page, in Blender              | `tools/render/`                      |

You can also run one step, for example `.venv/bin/python -m odyssey build pcb`. The command is in `odyssey.py`. Logs
and half-finished files go to `out/`. `case`, `pcb` and `renders` also remake the 3D models in `bin/case/`.

`case` and `renders` need only the setup in [Change the case](#change-the-case). `pcb` takes about 2 hours and replaces
the finished boards in `pcb/`. It also needs KiCad 10 (`flatpak install flathub org.kicad.KiCad`), gcc, ImageMagick and
zip. `firmware` needs make, and Docker or Podman. If something is missing, the build says so before it starts.

- `case/generator/generator.py` runs the numbered files in `case/generator/stages/` one after another, as if they were
  one long script.
- `case/source/` makes the key layout: where each key sits and how it tilts. The result is saved in
  `case/generator/data/`, and both the case and the boards are built around it. `tools/assets.py` runs it. You need it
  only to move keys.
- `components/` holds 3D models of switches, keycaps and other bought parts, for the pictures.

The code calls keys by column and row. `c0r0` is in the outer column and the number row; `c6` is the inner column. The
thumb keys are `U2` and `U3` (upper row) and `T3`, `T2` and `N` (lower row), from the key well inwards.

## Licence

Odyssey is licensed under [CC BY-NC-SA 4.0](LICENSE):

- You may build it, change it and share it, but not for commercial use.
- You must credit Odyssey by asmodeus812, link to this repository and the license, and say what you changed.
- If you share a changed version, it must have the same license.

Some parts are by others and keep their own licences. The controller boards are based on a CC BY 4.0 design. See
[`pcb/controller/LICENSE`](pcb/controller/LICENSE). The hot-swap socket footprint of the key-well boards is from
[daprice/keyswitches.pretty](https://github.com/daprice/keyswitches.pretty) (CC BY-SA 4.0).
