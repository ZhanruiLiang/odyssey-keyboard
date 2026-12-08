"""Build the left half of the case. `python -m odyssey build case` runs this, then mirrors the parts.

    generator.py OUT_PREFIX [SETTINGS.json] [--until NN]

It runs the files in stages/ in order, as if they were one long script: a stage can use every name
that the ones before it made. Each stage starts with a list of the names it takes and provides.

    00           settings and keys
    01 to 04     the case seen from above: the openings for the keys, and the outline
    05 to 07     the heights of the top surface
    08, 09       the first solid: the shell under that surface, and the floor that the keys sit on
    10 to 13     the inside, hollowed out to fit the boards
    14           clips and hooks for the boards, and the bottom cover
    15 to 17     the display window, and the cut between the case and the palm rest
    18           the USB port and the power switch
    19           write the files
    20           measure the result, for the tests in case/checks/gates.py

Writes OUT_PREFIX.stl (the case) and beside it the palm rest, covers and rails, models of the
controller board and the display, and pictures for checking the result.

SETTINGS.json holds {setting name: value}. A missing setting keeps the default in the stage's code.
Besides dimensions, there are settings for extra output:
    STEPDUMP=<file>       data for case/checks/gates.py
    FLEXDUMP=<folder>     data for case/scripts/place_pcb.py
    PORTSDUMP=<file>      data for components/source/mocks.py
    SKINMAP, FLEXRENDER   '0' skips the pictures
--until NN stops after stage NN.
"""
import glob
import json
import os
import random
import sys
import time

# trimesh gives the parts of the controller model random names. If two were the same, one part would
# be lost. With this seed that doesn't happen.
random.seed(0)

HERE = os.path.dirname(os.path.abspath(__file__))


def load_settings(path):
    with open(path) as f:
        return json.load(f)


def main():
    args = sys.argv[1:]
    until = None
    if '--until' in args:
        i = args.index('--until')
        until = args[i + 1]
        del args[i : i + 2]
    if not args:
        sys.exit(__doc__)
    settings = load_settings(args[1]) if len(args) > 1 else {}

    namespace = {
        '__name__': '__main__',
        '__file__': __file__,
        'SETTINGS': settings,
        'output_prefix': args[0],
    }
    stages = sorted(glob.glob(os.path.join(HERE, 'stages', '[0-9][0-9]_*.py')))
    start = time.time()
    for number, path in enumerate(stages, 1):
        name = os.path.basename(path)[:-3]
        elapsed = time.time() - start
        print('[case %2d/%d] %s (%.0fs)' % (number, len(stages), name, elapsed), flush=True)
        with open(path) as f:
            code = compile(f.read(), path, 'exec')
        exec(code, namespace)
        if until and name.startswith(until):
            break


if __name__ == '__main__':
    main()
