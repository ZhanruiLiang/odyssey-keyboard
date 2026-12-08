# Wiring: boards and firmware

This is how the boards are wired, read from the `.kicad_pcb` files in `pcb/`. The firmware in `firmware/config/` was
checked against it, and it agrees. Use it to trace a dead key, or when you change the boards or the pin settings.

Names used here:

- `r0` to `r4` are the rows of keys, from the number row to the bottom row.
- `c0` to `c6` are the columns, from the outer one (little finger) to the inner one.
- The thumb keys are `U2` and `U3` (upper row) and `T3`, `T2` and `N` (lower row). From the key well inwards: U2, U3
  and T3, T2, N.

## Key matrix

The controller drives one line per row of keys and reads one line per column. Pressing a key joins its row line to
its column line, through a diode. ZMK calls this `row2col`.

J3 is the 16-pin cable connector to the key-well board, and J5 is the 10-pin one to the thumb board. Pin numbers are
those on the controller board.

| Keys                | Line  | J3 pin | J5 pin | nice!nano pad | nice!nano pin | Chip pin     |
| ------------------- | ----- | ------ | ------ | ------------- | ------------- | ------------ |
| row r0              | ROW_0 | 12     |        | 20            | D21           | P0.31        |
| row r1              | ROW_1 | 11     |        | 12            | D9            | P1.06        |
| row r2              | ROW_2 | 10     |        | 11            | D8            | P1.04        |
| row r3              | ROW_3 | 9      |        | 10            | D7            | P0.11        |
| row r4              | ROW_4 | 8      |        | 9             | D6            | P1.00        |
| thumbs T3, T2, N    | ROW_5 |        | 7      | 8             | D5            | P0.24        |
| thumbs U2, U3       | ROW_6 |        | 6      | 7             | D4            | P0.22        |
| column c0           | COL_0 | 5      |        | 13            | D10           | P0.09 (NFC1) |
| column c1           | COL_1 | 6      |        | 14            | D16           | P0.10 (NFC2) |
| column c2           | COL_2 | 7      |        | 15            | D14           | P1.11        |
| column c3, N and U3 | COL_3 | 13     | 8      | 16            | D15           | P1.13        |
| column c4, T2, U2   | COL_4 | 14     | 9      | 17            | D18           | P1.15        |
| column c5, T3       | COL_5 | 15     | 10     | 18            | D19           | P0.02        |
| column c6           | COL_6 | 16     |        | 19            | D20           | P0.29        |

The chip uses P0.09 and P0.10 for NFC by default. The firmware turns that off with `nfct-pins-as-gpios`.

## Flat cables

Pin k of one end goes to pin k of the other: controller J3 to the key-well board, and controller J5 to the thumb board.
Every connector starts the same way: pin 1 is LED data, pin 2 ground, pin 3 power (VCC). Pin 4 is the LED data that
comes back from that board (on the add-on connector, pin 4 is free).

A pin header next to each connector carries the same lines in the same order. The connectors touch both faces of the
cable, so it doesn't matter which face is up.

## LEDs

The 37 LEDs of a half form one chain. Data leaves the nice!nano at pad 1 (P0.06), passes through the thumb board, then
the key-well board, and ends at pin 1 of the add-on connector J1. The order is the same on both halves:

| Index    | Keys                                             |
| -------- | ------------------------------------------------ |
| 0 to 4   | thumbs U2, U3, N, T2, T3                         |
| 5 to 9   | c0, from r0 to r4                                |
| 10 to 14 | c1: r2, r1, r0, r3, r4                           |
| 15 to 19 | c2, from r4 to r0                                |
| 20 to 24 | c3, from r4 to r0                                |
| 25 to 29 | c4, from r4 to r0                                |
| 30 to 33 | c5, from r3 to r0                                |
| 34 to 36 | c6, from r0 to r2                                |

## Power and the add-on connector

- The LEDs and the add-on connector run on VCC, the nice!nano's 3.3 V output (pad 21). The firmware can switch VCC off
  with P0.13.
- The battery plugs into J7. The back-wall switch on J8 turns the half on. The `PWR` slide switch on the board is in
  parallel with it, and is left empty.
- The add-on connector J1 and its header J2 have the same pins. A display uses J2.
- To add more LEDs, connect pin 1 to the data input of the first one, and raise `chain-length` in
  `firmware/config/boards/shields/odyssey/boards/nice_nano_nrf52840_zmk.overlay`.

| J1 / J2 pin | Goes to                        | Display |
| ----------- | ------------------------------ | ------- |
| 1           | data from the last LED         |         |
| 2           | GND                            | GND     |
| 3           | VCC                            | VCC     |
| 4, 5        | only the same pin of J1 and J2 |         |
| 6           | P0.20 (pad 6, D3)              | SCL     |
| 7           | P0.17 (pad 5, D2)              | SDA     |
| 8           | P0.08 (pad 2, D0)              |         |

## Not checked yet

- The cables inside the case: a fold in the key-well cable can swap its edges. Check with a multimeter that pin 1 reaches
  pin 1 before you first connect power.
- The nice!nano's position: the boards expect its USB port at the top edge of the controller board.
