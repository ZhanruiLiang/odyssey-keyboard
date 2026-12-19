# MDA Profile Keycap STEP Models

Individual AP214 `.step` CAD models split losslessly from Keychron's official MDA profile reference assembly (`source/mda_profile_20260410.stp`).

## Coordinate System

Every split `.step` file is aligned to Odyssey's local key coordinate axes (millimetres):

- **Origin `(0, 0, 0)`:** Primary Cherry MX switch stem axis (`X = 0, Y = 0`), resting on the bottom plane of the keycap skirt (`Z = 0`).
- **`+X`:** Right across the key width.
- **`+Y`:** Back toward the number/function row (`-Y` faces the user).
- **`+Z`:** Up toward the spherical finger dish.

Each double-shot keycap retains both mating NURBS solids (`<name>_shell` outer cap + `<name>_core` inner core with Cherry MX cross stem and 12 mm stabilizer stems on ≥ 2u keys).

## Files

| File | Row | Size | Width × Depth × Height (mm) | Notes |
| --- | --- | --- | --- | --- |
| `mda_r5_1u.step` | R5 (Function row) | 1u | 18.20 × 18.20 × 12.76 | Tallest back row |
| `mda_r4_1u.step` | R4 (Number row) | 1u | 18.20 × 18.20 × 10.51 | Odyssey `r0` number row |
| `mda_r4_2u.step` | R4 (Number row) | 2u | 37.20 × 18.20 × 10.50 | Backspace (`±12 mm` stabs) |
| `mda_r4_r3_2u_vert.step` | R4–R3 | 2u vertical | 18.20 × 37.20 × 7.81 | Numpad `+` (`±12 mm` Y stabs) |
| `mda_r3_1u.step` | R3 (Top alpha) | 1u | 18.20 × 18.20 × 7.75 | Odyssey `r1` QWERTY row |
| `mda_r3_1.5u.step` | R3 (Top alpha) | 1.5u | 27.70 × 18.20 × 7.75 | Tab / `\`, or Odyssey `thumb_key_size = 1.5` |
| `mda_r2_1u.step` | R2 (Home row) | 1u | 18.20 × 18.20 × 7.83 | Odyssey `r2` home row |
| `mda_r2_1.75u.step` | R2 (Home row) | 1.75u | 32.46 × 18.20 × 7.84 | Caps Lock |
| `mda_r2_2.25u.step` | R2 (Home row) | 2.25u | 41.95 × 18.20 × 7.84 | ANSI Enter (`±12 mm` stabs) |
| `mda_r2_r1_2u_vert.step` | R2–R1 | 2u vertical | 18.20 × 37.20 × 9.05 | Numpad `Enter` (`±12 mm` Y stabs) |
| `mda_r1_1u.step` | R1 (Bottom row) | 1u | 18.20 × 18.20 × 9.08 | Odyssey `r3` bottom alpha / `r4` / upper thumb |
| `mda_r1_1.25u.step` | R1 (Bottom row) | 1.25u | 22.95 × 18.20 × 9.07 | Odyssey lower thumb keys (`T3`, `T2`, `N` at default `thumb_key_size = 1.25`) |
| `mda_r1_2u.step` | R1 (Bottom row) | 2u | 37.20 × 18.20 × 9.07 | Numpad `0` / 2u thumb (`±12 mm` stabs) |
| `mda_r1_2.75u.step` | R1 (Bottom row) | 2.75u | 51.45 × 18.21 × 9.03 | Right Shift (`±12 mm` stabs) |
| `mda_r1_6.25u_core.step` | R1 (Spacebar) | 6.25u (core) | 116.17 × 16.49 × 7.67 | Upstream file includes only the inner stem/rib insert for 6.25u |
| `source/mda_profile_20260410.stp` | All | Full set | — | Unmodified upstream Keychron STEP assembly |

## Source & Licence

- **Upstream repository:** [Keychron/Keychron-Keyboards-Hardware-Design — `Keycap Profiles/MDA Profile`](https://github.com/Keychron/Keychron-Keyboards-Hardware-Design/tree/main/Keycap%20Profiles/MDA%20Profile)
- **Licence:** [Keychron Hardware Design License](https://github.com/Keychron/Keychron-Keyboards-Hardware-Design/blob/main/LICENSE) (source-available for personal, educational, non-commercial, and compatible accessory design use; retains Keychron's upstream terms separately from Odyssey's CC BY-NC-SA 4.0 licence).
