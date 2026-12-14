"""Remake the files that the build reads but doesn't make itself. You rarely need this.

    python tools/assets.py inputs [--config FILE] [--low-memory]

  inputs  the key layout, from [layout] in odyssey.toml, and what follows from it, in case/generator/data/ and
          pcb/lib/. Run it after you move keys. Stops first if the key-well board cannot bend to the layout.
"""
import argparse
import json
import os
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = 'case/generator/data'
sys.path.insert(0, REPO)
from odyssey import (  # noqa: E402
    LAYOUT_USED,
    WORK,
    BuildError,
    Builder,
    layout_env,
    load_config,
    make_folder,
    run,
    say,
)


def make_layout(bld, work, log, env):
    say('  key layout')
    target = os.path.join(work, 'layout')
    job = bld.heavy(['sh', 'case/source/layout/layout.sh', target])
    run(job, log, 1200, dict(bld.env, **env))
    check_board_bends(os.path.join(target, 'keyframes.json'), env)
    shutil.copy(os.path.join(target, 'keyframes.json'), os.path.join(DATA, 'keyframes.json'))


def check_board_bends(keyframes, env):
    """Stop, in about a second and before anything is replaced, if the key-well board cannot bend to the pinky's
    number row: pinky_number_row_back takes c0r0 and c1r0 off their column's arc.
    """
    sys.path.insert(0, os.path.join(REPO, 'pcb', 'well'))
    import geom

    settings = [float(env[name]) for name in ('PINKY_NUMBER_ROW_BACK', 'PINKY_STAGGER', 'CURL_C0C1')]
    problems = geom.number_row_problems(keyframes, *settings)
    if problems:
        raise BuildError('\n'.join(problems))


def make_holders(bld, log, env):
    say('  switch holders')
    layout = os.path.join(DATA, 'keyframes.json')
    run([bld.py, 'case/source/holders/holders.py', layout, DATA], log, 300, dict(bld.env, **env))


def inputs(bld):
    env = layout_env(bld.cfg)
    work = make_folder(WORK, 'inputs')
    log = os.path.join(work, 'inputs.log')
    make_layout(bld, work, log, env)
    make_holders(bld, log, env)

    py = bld.py
    lib = os.path.join(REPO, 'pcb/lib')
    lib3d, lib_hdgc = os.path.join(lib, 'lib3d'), os.path.join(lib, 'lib_hdgc')
    model_16p = bld.heavy([py, 'make16p_model.py'])
    for what, cmd, folder, timeout in (
        ('board box', [py, 'case/source/board_box.py', DATA + '/board_box.npz'], REPO, 120),
        ('footprints', [py, 'pcb/lib/footprints/make_footprints.py'], REPO, 120),
        ('box models', [py, 'pcb/lib/box_models.py'], REPO, 120),
        ('socket models', [py, 'gen_models.py'], lib3d, 300),
        ('connector library', [py, '-I', 'make_lib.py'], lib_hdgc, 300),
        ('16-pin connector model', model_16p, lib_hdgc, 1200),
    ):
        say('  ' + what)
        run(cmd, log, timeout, bld.env, folder)
    with open(LAYOUT_USED, 'w') as f:  # `build` compares [layout] with it
        json.dump(env, f, indent=1)
        f.write('\n')


ASSETS = {'inputs': inputs}


def parse_args():
    description, _, details = __doc__.split('\n', 2)
    parser = argparse.ArgumentParser(
        prog='python tools/assets.py',
        description=description,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=details,
    )
    parser.add_argument('asset', choices=list(ASSETS))
    parser.add_argument(
        '--config',
        default=os.path.join(REPO, 'odyssey.toml'),
        help='settings file (default: odyssey.toml)',
    )
    parser.add_argument(
        '--low-memory', action='store_true', help='stop a job that uses more than 10 GB of memory'
    )
    return parser.parse_args()


def main():
    args = parse_args()
    args.out = os.path.join(REPO, 'bin')
    args.config = os.path.abspath(args.config)  # relative to where the user is
    os.chdir(REPO)
    try:
        cfg = load_config(args.config)
        layout_env(cfg)  # only to find mistakes in the settings before anything runs
        ASSETS[args.asset](Builder(args, cfg))
    except BuildError as e:
        sys.exit('assets: error: %s' % e)


if __name__ == '__main__':
    main()
