"""make_footprints.py [OUT_ROOT]: adapt existing footprints for the key boards.

A footprint is a part's pads and outline on a circuit board. upstream/ has the unchanged originals;
Kailh_socket_MX there is from daprice/keyswitches.pretty (CC BY-SA 4.0). This makes:
  Kailh_socket_MX       a switch socket, unchanged
  SK6812MINI-E_RM_W2    an LED, with its pads moved out by 0.075 mm
They go to pcb/well/lib/ and pcb/thumbs/lib/ (or the same folders in OUT_ROOT).
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
UPSTREAM = os.path.join(HERE, 'upstream')
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))


def read_upstream(name):
    with open(os.path.join(UPSTREAM, name + '.kicad_mod')) as f:
        return f.read()


def write_footprint(folder, name, text):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name + '.kicad_mod')
    with open(path, 'w') as f:
        f.write(text)
    print('wrote', path)


def replace_one(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def move_led_pads(text):
    text = replace_one(
        text,
        '(footprint "LED_SK6812MINI-E_3.2x2.8mm_P1.5mm_ReverseMount"',
        '(footprint "SK6812MINI-E_RM_W2"',
    )
    for x in ('-2.725', '2.725'):
        for y in ('0.75', '-0.75'):
            moved = x.replace('2.725', '2.8')
            text = replace_one(text, f'\t\t(at {x} {y})\n', f'\t\t(at {moved} {y})\n')
    return text


def main():
    root = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else REPO
    well = os.path.join(root, 'pcb', 'well', 'lib', 'well.pretty')
    thumbs = os.path.join(root, 'pcb', 'thumbs', 'lib', 'thumbs.pretty')

    write_footprint(well, 'Kailh_socket_MX', read_upstream('Kailh_socket_MX'))

    led = move_led_pads(read_upstream('LED_SK6812MINI-E_3.2x2.8mm_P1.5mm_ReverseMount'))
    write_footprint(well, 'SK6812MINI-E_RM_W2', led)
    write_footprint(thumbs, 'SK6812MINI-E_RM_W2', led)


if __name__ == '__main__':
    main()
