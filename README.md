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

| Part                                | Qty                  | File                                                  |
| ----------------------------------- | -------------------- | ----------------------------------------------------- |
| Case                                | 1 per half           | `bin/case/case_L.3mf`, `case_R.3mf`                   |
| Palm rest                           | 1 per half           | `bin/case/palm_L.3mf`, `palm_R.3mf`                   |
| Case cover                          | 1 per half           | `bin/case/cover_case_L.3mf`, `cover_case_R.3mf`       |
| Palm-rest cover                     | 1 per half           | `bin/case/cover_palm_L.3mf`, `cover_palm_R.3mf`       |
| Logo plate (instead of the display) | 1 per half, optional | `bin/case/display_plate_L.3mf`, `display_plate_R.3mf` |

### Bill of materials

The flat cables (FFC: flexible flat cable, 1.0 mm pitch) connect the key-well and thumb boards to the controller
board.

| Part                                | Qty                         | Model                                                                | Store                                                                                                                                                                                          | Notes                                                                           |
| ----------------------------------- | --------------------------- | -------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| MX-compatible switch                | 74 (37 per half)            | any MX, 3-pin or 5-pin                                               | [splitkb](https://splitkb.com/collections/switches)                                                                                                                                            |                                                                                 |
| Keycap                              | 74: 68 x 1u, 6 x 1.25u      | any MX-stem set                                                      | [splitkb](https://splitkb.com/collections/keycaps); 1.25u: [SP Keyboards](https://spkeyboards.com/products/dsa-1-25-space)                                                                     | The 1.25u caps go on the three lower thumb keys; other sizes: `thumb_key_size`  |
| Hot-swap socket                     | 74                          | Kailh CPG151101S11 (MX)                                              | [splitkb](https://splitkb.com/products/kailh-hotswap-sockets)                                                                                                                                  | Take the MX type, not Choc                                                      |
| RGB LED                             | 74                          | Opsco SK6812MINI-E                                                   | [LCSC](https://www.lcsc.com/product-detail/C5149201.html)                                                                                                                                      | Reverse mount: it shines through the board                                      |
| Diode                               | 74                          | 1N4148W, SOD-123                                                     | [LCSC](https://www.lcsc.com/product-detail/Switching-Diode_Diodes-Incorporated-1N4148W-7-F_C83528.html)                                                                                        |                                                                                 |
| Capacitor                           | 74                          | 100 nF, 16 V, X7R, 0402, for example Samsung CL05B104KO5NNNC         | [LCSC](https://www.lcsc.com/product-detail/C1525.html)                                                                                                                                         |                                                                                 |
| Flat-cable connector, 16-pin        | 4                           | HDGC 1.0-B-16P                                                       | [LCSC](https://lcsc.com/product-detail/FFC-FPC-Flat-Flexible-Connector-Assemblies_HDGC-1-0-B-16P_C2915479.html)                                                                                | Must be the through-hole type: 1.0-B-16PB and -16PWB don't fit                  |
| Flat-cable connector, 10-pin        | 4                           | HDGC 1.0-B-10P                                                       | [LCSC search](https://www.lcsc.com/search?q=HDGC%201.0-B-10P)                                                                                                                                  |                                                                                 |
| Flat-cable connector, 8-pin         | 2 (optional)                | HDGC 1.0-B-8P                                                        | [LCSC search](https://www.lcsc.com/search?q=HDGC%201.0-B-8P)                                                                                                                                   | Add-on port; not needed for the keyboard or the display                         |
| Flat cable, 16-pin                  | 2                           | any 1.0 mm pitch FFC, 200 mm                                         | [LCSC](https://www.lcsc.com/product-detail/C12157.html)                                                                                                                                        | Key-well board to controller board                                              |
| Flat cable, 10-pin                  | 2                           | any 1.0 mm pitch FFC, 150 mm                                         | [LCSC](https://www.lcsc.com/product-detail/ffc-cable-flexible-flat-cable_shou-han-ffc-1-0-10p-150mm_C6936403.html)                                                                             | Thumb board to controller board                                                 |
| Pin header, 2x40                    | 1 (2 for hand wiring)       | any 2.54 mm header                                                   | [LCSC](https://www.lcsc.com/product-detail/C2333.html)                                                                                                                                         | Break off a 2x4 piece for each display                                          |
| JST PH 2-pin socket, vertical       | 4                           | JST B2B-PH-K                                                         | [LCSC](https://www.lcsc.com/product-detail/C131337.html)                                                                                                                                       |                                                                                 |
| JST PH 2-pin lead, pre-crimped      | 2                           | any, with a JST PHR-2 plug; 26 AWG, 200 mm                           | [BerryBase](https://www.berrybase.de/en/cable-lipo-compatible-with-2-pin-jst-ph-2.0mm-connector-awg26-20cm)                                                                                    | Back-wall power switch to controller board; trim to length                      |
| Controller                          | 2                           | nice!nano v2                                                         | [splitkb](https://splitkb.com/products/nice-nano), [Typeractive](https://typeractive.xyz/products/nice-nano)                                                                                   |                                                                                 |
| Controller socket                   | 4 (2 per controller)        | any 1x12 female header, 2.54 mm, 8.5 mm tall                         | [LCSC](https://www.lcsc.com/product-detail/C2905419.html)                                                                                                                                      | Not the low-profile type: the case has the controller's USB port at this height |
| Reset button                        | 2                           | Alps Alpine SKQGABE010                                               | [LCSC](https://www.lcsc.com/product-detail/C115351.html)                                                                                                                                       |                                                                                 |
| Slide switch, back wall             | 2                           | G-Switch SS-12F13-G070                                               | [LCSC](https://www.lcsc.com/product-detail/C2848930.html)                                                                                                                                      | The wall cutout is sized for it                                                 |
| USB-C panel extender                | 2                           | CoolGear CG-U3CMCF-PM                                                | [CoolGear](https://www.coolgear.com/?p=11118), [DigiKey](https://www.digikey.com/en/products/detail/coolgear/CG-U3CMCF-PM/13561470)                                                            | The wall cutout is sized for it                                                 |
| LiPo battery                        | 2                           | any 503450 size with a JST PH plug                                   | [Eckstein](https://eckstein-shop.de/V-TEC-Battery-EN)                                                                                                                                          | **At most 6 mm thick and 40 mm wide. Check the plug's polarity**                |
| OLED display                        | 2 (optional)                | any 0.91 in 128x32 I2C module, SSD1306                               | [TinyTronics](https://www.tinytronics.nl/en/displays/oled/0.91-inch-oled-display-128*32-pixels-white-i2c), [AZ-Delivery](https://www.az-delivery.de/en/products/0-91-zoll-i2c-oled-display)    | Its circuit board must be 38 x 12 mm                                            |
| Dupont jumper wire, female-female   | 8 (optional, 4 per display) | any, 200 mm                                                          | [TinyTronics](https://www.tinytronics.nl/en/cables-and-connectors/cables-and-adapters/prototyping-wires/dupont-compatible-and-jumper/dupont-jumper-wire-female-female-20cm-10-wires)           |                                                                                 |
| M3 heat-set insert                  | 16                          | any 5.7 mm long, 4.6 mm outer diameter, for example ruthex RX-M3x5.7 | [3DJake](https://www.3djake.com/ruthex/threaded-insert-m3-100-pieces)                                                                                                                          | For another size, see [Change the case](#change-the-case)                       |
| M3 countersunk screw, bottom covers | 16                          | M3 x 8 mm, ISO 10642                                                 | [Accu](https://accu-components.com/us/countersunk-socket-head-screws/5423-SSK-M3-8-A2)                                                                                                         | Not longer: a 10 mm screw hits the end of the hole                              |
| M3 countersunk screw, palm rest     | 4                           | M3 x 10 mm, ISO 10642                                                | [Accu](https://accu-components.com/us/countersunk-socket-head-screws/5424-SSK-M3-10-A2)                                                                                                        |                                                                                 |
| M3 hex nut, palm rest               | 4                           | 5.5 mm across flats (ISO 4032)                                       | [Accu](https://accu-components.com/us/hexagon-nuts/7888-HPN-M3-A2)                                                                                                                             |                                                                                 |
| #4-40 screw and nut, USB-C extender | 4 each                      | #4-40 x 3/8 in (9.5 mm) pan head                                     | DigiKey: [screw](https://www.digikey.com/en/products/detail/b-f-fastener-supply/PMS-440-0038-PH/274992), [nut](https://www.digikey.com/en/products/detail/keystone-electronics/7248-3/2746551) |                                                                                 |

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

Every connector has a square pad and a printed "1" at pin 1. **Pin 1 is LED data on every board, so pin 1 goes to pin 1.** Pin 2 is ground and pin 3 is power.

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
| 1   | Mod layer | 6   | Num Lock | =    | /   | \*    | -     |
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

The case is generated from the settings in [`odyssey.toml`](odyssey.toml). Every value in it is the default: delete a
line to go back to it. To keep several versions, copy the file and build with `--config FILE`. A value outside its
range is refused before anything is built. An extreme value inside it can still make the build stop; the message
names the setting to change.

The build runs on Linux. It needs Python 3.14 and [Flatpak](https://flatpak.org), which installs Blender:

```sh
python3.14 -m venv .venv
.venv/bin/pip install -r requirements.txt
flatpak install flathub org.blender.Blender
.venv/bin/python -m odyssey build case
```

The new parts go to `bin/case/`. The build takes about 5 minutes and up to 10 GB of memory. With `--low-memory` (Linux
with systemd only), a build that needs more is stopped before it can freeze your computer.

### Case settings

These are under `[case]`. They change only the printed parts, never the boards. Lengths are in mm.

#### Output

Under `[output]`.

| Setting  | Default      | What it does                                                                                        |
| -------- | ------------ | --------------------------------------------------------------------------------------------------- |
| `format` | `"3mf"`      | The parts are always written as 3MF. `"stl"`, `"obj"` or `"ply"` writes them in that format as well |
| `halves` | `["L", "R"]` | Which halves to write: `["L"]`, `["R"]` or both                                                     |

#### Keys and lips

A plate is the surface a switch clips into. A lip is the edge of the case around the keys.

| Setting         | Default | What it does                                                                                                                                                                                                                                                                 |
| --------------- | ------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `key_clearance` | 1.0     | Gap between each keycap and the edge of its opening, 0.5 to 1.1. Some layouts allow less (long or rolled thumb keys): the case between the thumb openings and the key-well openings must stay at least 0.4 wide, and the message says the most this `[layout]` allows        |
| `keycap_height` | 16.0    | Height of the space kept free above each plate for the keycap, 10 to 18. Raise it for tall keycaps                                                                                                                                                                           |
| `rim_side`      | 4.5     | Height of the left and right lips above the plates, 0 to 8                                                                                                                                                                                                                   |
| `rim_front`     | 3.0     | Height of the lip in front of the bottom row, 0 to 3.5                                                                                                                                                                                                                       |
| `rim_back`      | 5.0     | Height of the lip behind the number row, 0 to 8                                                                                                                                                                                                                              |
| `rim_thumb`     | 2.5     | Height of the lip around the thumb keys, 0 to 8                                                                                                                                                                                                                              |
| `side_lift`     | 2.0     | Raises the left and right sides of the case above those lips, to hide more of the switches, 0 to 6. `rim_side` + `side_lift` must stay below `keycap_height`. The palm rest, front and back stay as they are. Below about 1.3 the inner side still rises 1.3, to stay smooth |

#### Outline

| Setting              | Default | What it does                                                                                                 |
| -------------------- | ------- | ------------------------------------------------------------------------------------------------------------ |
| `back_margin`        | 9.0     | Width of the case behind the number-row keycaps, where it is narrowest, 7 to 30                              |
| `pinky_margin`       | 11.0    | Width of the case beside the outer pinky column, 3 to 30                                                     |
| `thumb_margin`       | 10.0    | Width of the case outside the thumb keys, 8 to 13. More makes a second hump on the palm rest                 |
| `corner_radius`      | 20.0    | Radius of the two back corners, 1 to 38. Above about 25 the back moves out to keep room for the controller   |
| `palm_corner_radius` | 25.0    | Radius of the palm rest's front corner on the pinky side, 1 to 40. The inner front corner is 1.25 times this |
| `top_edge_round`     | 2.5     | Radius of the round on the outer top edge, 0 to 6                                                            |
| `opening_edge_round` | 1.5     | Radius of the round on the edges of the key openings, 0.5 to 2.5                                             |

The case beside the key openings is at least 2.5 mm wide, or as wide as `top_edge_round` and `opening_edge_round`
need together where that is more (up to 5.9 mm). With a small `pinky_margin`, a large `corner_radius` would cut into
it beside the pinky keys: the back pinky corner is then made just small enough to keep it. The pinky side moves out
when `pinky_margin` is less than that width, the back on the pinky side moves out when the keys turned on their
columns come closer to it than that, and the inner back corner is made smaller when `corner_radius` leaves the
controller no room. The build says so each time.

#### Palm rest

The heights are measured on the finished top surface. The front heights are from the key datum: the desk, when the keys
are not lifted. A thicker cover lifts the keys (see `cover_thickness`), and the palm rest rises with them. The apex is
measured from the edge of the thumb opening behind it, so it follows the thumb keys.

| Setting                   | Default | What it does                                                                                                                                                                             |
| ------------------------- | ------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `palm_length`             | 85.0    | How far the palm rest reaches in front of the lowest key, 70 to 100                                                                                                                      |
| `palm_apex_height`        | 1.4     | Height of the highest point, in front of the main thumb key, above the edge of the thumb opening there, 0 to 3.9. It stops below the thumb keycaps                                      |
| `palm_apex_offset`        | -9.5    | Where that highest point is, sideways: how far to the inner side of the main thumb key's middle, -25 to 10. Below 0 it moves towards the pinky. The ridge runs from it to the front edge |
| `palm_inner_slope`        | 8.0     | How steeply, in degrees, the front half of the palm rest falls from the ridge to the inner side, 3 to 12. Nearer to the thumbs it follows the edge of their opening                      |
| `palm_front_height`       | 28.7    | Height at the front edge, below the ridge, 20 to 40                                                                                                                                     |
| `palm_front_pinky_height` | 20.4    | Height at the front corner on the pinky side, 12 to 40                                                                                                                                  |
| `split_offset`            | 7.0     | Distance from the key openings forward to the seam between case and palm rest, at least, 0 to 20. The seam moves further forward where a cover screw needs the room                       |
| `split_chamfer`           | 0.8     | 45 degree chamfer on both visible edges of the seam, 0 to 2                                                                                                                              |
| `nut_width`               | 5.7     | Width of the pockets for the palm rest's M3 nuts: 5.5 across flats plus 0.2 clearance. 5.5 to 5.95: wider, the nut turns in its pocket                                                   |

#### Shell

| Setting           | Default | What it does                                                                            |
| ----------------- | ------- | --------------------------------------------------------------------------------------- |
| `top_skin`        | 3.0     | Thickness of the top of the case, 2 to 3.5                                              |
| `skin_min`        | 1.2     | Where the boards need room, the top gets thinner, but never thinner than this. 0.8 to 1.3 |
| `board_clearance` | 0.5     | Gap between the boards and the inside of the top, 0 to 1                                |
| `wall_thickness`  | 3.0     | Thickness of the outer wall, 2 to 3                                                     |

#### Bottom covers and inserts

Each cover is held by M3 countersunk screws in heat-set inserts.

| Setting               | Default | What it does                                                                                                                                                                                                                                                                                                   |
| --------------------- | ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cover_thickness`     | 3.0     | Thickness of the cover plates. A thicker cover lifts the keys, so that the parts under them stay 1 mm above it: after a change, run `python tools/assets.py inputs` (the build stops until you do). 2.2 to 4.75: thinner, the screw heads go through; thicker, the M3 x 8 screws grip less than 3 mm of thread |
| `cover_clearance`     | 0.2     | Gap around each cover in its recess, and between the case cover and the palm-rest cover, 0.05 to 1                                                                                                                                                                                                             |
| `cover_ledge`         | 2.5     | Width of the ledge the cover rests on, 1.5 to 4                                                                                                                                                                                                                                                                |
| `insert_diameter`     | 4.6     | Outer diameter of your heat-set inserts, 3.15 to 6                                                                                                                                                                                                                                                             |
| `insert_length`       | 5.7     | Length of your heat-set inserts, 3 to 8. The holes for them follow both settings: `insert_diameter` - 0.15 wide and `insert_length` + 1.0 deep, deeper where a thin cover lets the screws reach further (set `INSERT_HOLE` or `INS_DEEP` under `[case.advanced]` to choose them yourself)                      |
| `ear_diameter`        | 11.0    | Diameter of the posts that hold the inserts, 9.05 to 11                                                                                                                                                                                                                                                        |
| `screw_hole`          | 3.4     | Diameter of the screw holes in the covers, 3.05 to 3.6                                                                                                                                                                                                                                                         |
| `screw_head_diameter` | 6.9     | Width of the countersink for the screw heads, 6.82 to 7.0. An ISO 10642 M3 head is at most 6.72                                                                                                                                                                                                                |

#### Back wall and controller

| Setting                 | Default | What it does                                                                                                                                                      |
| ----------------------- | ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `usb_port_height`       | 13.0    | Height of the middle of the USB-C port above the desk, 9 to 24. A lower value is raised to the least that clears the ledge of the bottom cover: 10.8, more with a thicker cover or a wider ledge |
| `usb_port_offset`       | 20.0    | Sideways distance from the controller board's USB-C socket to the middle of the USB-C port, toward the pinky side, 16 to 30. Where the back wall curves into the corner (a large `corner_radius`), the port moves on to where it is straight                                      |
| `switch_offset`         | 4.3     | Gap along the back wall from the USB-C port's plate to the power switch, which is on the pinky side of the port, 0.8 to 30                                       |
| `switch_clearance`      | 0.35    | Gap around the power switch's lever, 0 to 1.65                                                                                                                    |
| `battery_slot`          | 6.0     | Height of the slot for the battery under the controller board, 5 to 8                                                                                             |
| `rail_clearance`        | 0.35    | Gap between the controller board and the rails over it, 0.1 to 1                                                                                                  |
| `reserve_header_space`  | true    | Keeps room for pin headers on the boards' 2x8 and 2x5 positions, for hand wiring                                                                                  |
| `usb_cable_bend_radius` | 10.0    | How tightly the USB cable from the back wall to the controller may bend, 5 to 15. A larger radius, for a stiffer cable, moves the board forward                   |

#### Display

| Setting               | Default | What it does                                                                                                               |
| --------------------- | ------- | -------------------------------------------------------------------------------------------------------------------------- |
| `display_window`      | true    | A window for the 0.91 in 128x32 OLED display. `false` leaves it out: then print the logo plates                            |
| `display_wall_margin` | 12.6    | Distance from the outer face of the inner side wall to the window, 6 to 14. Ignored when `display_window` is `false`      |

#### Build

| Setting              | Default | What it does                                                                                   |
| -------------------- | ------- | ---------------------------------------------------------------------------------------------- |
| `surface_resolution` | 0.3     | Grid step of the top surface, 0.1 to 0.5. Smaller is finer and slower                          |
| `skin_map`           | true    | Writes `skin_map.png`, a picture of how thick the top of the case is                           |
| `flex_renders`       | true    | Writes `flexcav_sections.png` and `flexcav_bottom.png`, pictures of the boards inside the case |

#### Any other setting

Every number in `case/generator/stages/` that is read with `setting('NAME', default)` can be set under
`[case.advanced]`, by that name. The checks of the settings above use these values too; nothing else checks them.

### Move the keys

The settings under `[layout]` move keys. Moved keys need new key-well and thumb boards, and a new case: boards made
for another layout don't fit. The controller board stays the same. Lengths are in mm.

#### Columns

The columns are `c0` and `c1` (little finger), `c2` (ring finger), `c3` (middle finger), `c4` and `c5` (index finger)
and `c6`, the short column on the inner side. Each column is an arc of keys, number row at the back. Angles are in
degrees.

| Setting                 | Default | Range      | What it does                                                                                                                                                      |
| ----------------------- | ------- | ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `curl_c0_c1`            | 10      | 5 to 20    | How much further the top two keys of `c0` and `c1` curl up towards you, on top of the arc. Half of it is between rows 2 and 1, half between rows 1 and 0          |
| `curl_c2_c3`            | 0       | 0 to 10    | The same for `c2` and `c3`                                                                                                                                        |
| `curl_c4`               | 5       | 0 to 5     | The same for `c4`. More would put its number-row key over `c3`                                                                                                    |
| `curl_c5`               | 10      | 0 to 14    | The same for `c5` and `c6`                                                                                                                                        |
| `roll_c4`               | 5       | 4 to 8     | How far `c4` tilts sideways into the well: its inner edge rises. `c5` and `c6` tilt with it. Less leaves too little case over `c4r0`'s board                      |
| `roll_c5`               | 10      | 4 to 10.5  | How far `c5` tilts into the well in total. More, with a large `roll_c4` and `curl_c5`, makes the keys of `c5` and `c6` touch                                      |
| `c6_counter_roll`       | 10      | 8.5 to 20  | How much of `c5`'s tilt `c6` takes back, so that it is flatter than `c5`                                                                                          |
| `pinky_stagger`         | 0       | -2 to 6    | How much further, in mm, `c0` and `c1` sit towards you, along their arc. Below 0 they move away from you                                                          |
| `pinky_number_row_back` | 0       | 0 to 21.88 | How far, in mm, the number-row keys of `c0` and `c1` move straight back, keeping their tilt and height. At most until one of them is level with `c2r0`: see below |

With `pinky_number_row_back`, the case between rows 1 and 0 of `c0` and `c1` becomes a bridge: a strip of the top that
rises along the arc of the columns from the edge in front of it, goes on under the number-row keycaps until it is 1 mm
from them when pressed, and drops into their opening. Its front rises with the side of the case beside it
(`side_lift`), and its end under the keycaps stays where it is. Towards `c2` it ends in a straight wall, and the outer
edge of the case follows it. Until there is room for a top at least 1 mm wide between the rounded edges, there is no
bridge: the gap stays part of the opening, as between any two keys. The bridge starts at about 7.5 to 10.5 mm for most
layouts, later with a large `curl_c0_c1` (14 mm at `pinky_stagger` 0 and `curl_c0_c1` 15, 18 mm at 3 and 20). At -2
with 15 or 20, and at 0 with 20, there is none at all.

`tools/assets.py inputs` stops if the value is too large or bends the key-well board too much, and says which values
work:

- The number row may go back until one of its keys is level with `c2r0`. That is 12.96 mm at `pinky_stagger` -2 and
  `curl_c0_c1` 5, and 21.88 mm at 6 and 20. It is more with a larger `pinky_stagger` or `curl_c0_c1`, and a little less
  with a larger `curl_c2_c3`.
- The board between rows 1 and 0 bends no tighter than every other part of it. With a large
  `curl_c0_c1` and a small `pinky_stagger`, some values in between bend it too much: for example at `pinky_stagger` 0
  and `curl_c0_c1` 20 only 0 to 3.3 mm works, and at -2 and 10, 0 to 6.2 or 10.5 to the level of `c2r0`.

#### Thumb keys

There are five: `T3`, `T2` and `N` in the lower row, from the key well inwards, and `U2` and `U3` behind `T2` and `N`.

| Setting              | Default | Range          | What it does                                                                                                          |
| -------------------- | ------- | -------------- | --------------------------------------------------------------------------------------------------------------------- |
| `thumb_distance`     | 0       | 0 to 10        | How much further, in mm, the thumb keys sit from the key well. 0 is as close as they fit                              |
| `thumb_key_size`     | 1.25    | 1, 1.25 or 1.5 | Length of the three lower thumb keys, in keyboard units. Buy six keycaps of that size instead of 1.25u                |
| `thumb_spacing`      | 1       | 1 to 4         | Gap, in mm, between the switch holders of those three keys                                                            |
| `thumb_curve`        | 5       | 0 to 8         | How much more each of those three keys slopes down to the inner side than the one before, in degrees. 0 is a flat row |
| `upper_thumb_tilt`   | 4       | 0 to 15        | How far `U2` and `U3` tilt towards you, in degrees                                                                    |
| `upper_thumb_height` | 3       | 0 to 4         | How much higher, in mm, `U2` and `U3` are than the keys in front of them                                              |

#### Apply a layout

Change the values in `odyssey.toml`, then run these in order:

```sh
.venv/bin/python tools/assets.py inputs
.venv/bin/python -m odyssey build pcb
.venv/bin/python -m odyssey build case
```

1. `tools/assets.py inputs` works out the new key positions and switch holders. It stops if two keys come too close,
   or if the key-well board could not bend to them.
2. `build pcb` makes the new boards with their copper tracks and checks them in KiCad. It takes about 2 hours and
   needs everything listed in [How the code is organised](#how-the-code-is-organised).
3. `build case` builds the case around the new keys and boards. It stops if the boards would not fit or could not be
   put in.

Until all three have run, `build case` warns that the layout is not applied, or stops because the boards belong to
other keys. Then order the new boards from `bin/pcb/` and print the new case. The board sizes in
[Order the boards](#order-the-boards) are those of the default layout. To go back to it, undo the change in
`odyssey.toml` and run `git restore case/generator/data pcb bin/pcb`.

## How the code is organised

`.venv/bin/python -m odyssey build all` makes everything in `bin/`, in this order:

| Step       | What it does                                                       | Code                                  |
| ---------- | ------------------------------------------------------------------ | ------------------------------------- |
| `case`     | computes the case's shape, checks it and writes the files to print | `case/generator/`, `case/checks/`     |
| `pcb`      | makes the circuit boards in KiCad, with their copper tracks        | `pcb/well/`, `thumbs/`, `controller/` |
| `firmware` | compiles the ZMK firmware in a container                           | `firmware/`                           |
| `renders`  | makes the pictures at the top of this page, in Blender             | `tools/render/`                       |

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
