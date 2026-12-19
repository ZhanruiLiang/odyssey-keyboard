"""Standalone CLI entry point for SolidCraft case build and verification.

    python -m case.solidcraft build [--config odyssey.toml] [--out bin] [--keycaps]
    python -m case.solidcraft check [--out bin]
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import odyssey  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m case.solidcraft')
    sub = parser.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build', help='build timestamped bin/case/odyssey_case_<timestamp>.sc and run B-rep gates')
    b.add_argument('--config', default=os.path.join(REPO, 'odyssey.toml'))
    b.add_argument('--out', default=os.path.join(REPO, 'bin'))
    b.add_argument(
        '--rollback-mirror',
        action=argparse.BooleanOptionalAction,
        default=None,
        help='roll SolidCraft timeline back before Mirror Right Half on save',
    )
    b.add_argument(
        '--keycaps',
        action=argparse.BooleanOptionalAction,
        default=None,
        help='attach MDA profile keycap models from components/keycaps/mda/',
    )
    c = sub.add_parser('check', help='run SolidCraft B-rep & component gates on the latest odyssey_case_*.sc')
    c.add_argument('--out', default=os.path.join(REPO, 'bin'))
    args = parser.parse_args(argv)

    if args.cmd == 'build':
        fwd = ['build', 'case', '--config', args.config, '--out', args.out]
        if args.rollback_mirror is not None:
            fwd.append('--rollback-mirror' if args.rollback_mirror else '--no-rollback-mirror')
        if args.keycaps is not None:
            fwd.append('--keycaps' if args.keycaps else '--no-keycaps')
        odyssey.main(fwd)
    else:
        os.chdir(REPO)
        failed = odyssey.check_case(sys.executable, odyssey.PYTHON_ENV, out_dir=args.out)
        sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
