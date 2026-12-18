"""SolidCraft B-rep design verification gates for `odyssey_case.sc`.

    python case/checks/solidcraft_gates.py DESIGN.sc [SETTINGS.json]

Runs dimensional, hole/fit, closure, interference, parameter-presence, and live parameter-rebuild
checks on the saved SolidCraft design file using `solidcraft-cli`. Exits with 1 if any gate fails.
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GEN_DIR = os.path.abspath(os.path.join(HERE, '..', 'generator'))
sys.path.insert(0, GEN_DIR)

from solidcraft_case import (  # noqa: E402
    CASE_PARAMETERS,
    find_solidcraft_cli,
    load_layout_datums,
    resolve_parameter_values,
)


class Gates:
    def __init__(self):
        self.passed = 0
        self.failed = 0

    def check(self, name, ok, info=''):
        if ok:
            self.passed += 1
        else:
            self.failed += 1
        print('%-4s  %-54s %s' % ('PASS' if ok else 'FAIL', name, info), flush=True)


def run_cli_eval(cli, sc_path, extra_commands=None):
    if not extra_commands:
        res = subprocess.run([cli, 'eval', sc_path], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f'solidcraft-cli eval failed:\n{res.stderr or res.stdout}')
        return json.loads(res.stdout), []

    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as tf:
        json.dump({'commands': extra_commands}, tf)
        script_path = tf.name
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as mf:
        out_path = mf.name
    try:
        res = subprocess.run(
            [cli, 'run', script_path, '--in', sc_path, '--validation', 'off', '--results', '--json-out', out_path],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f'solidcraft-cli check script failed:\n{res.stderr or res.stdout}')
        with open(out_path, encoding='utf-8') as f:
            results = json.load(f)
        if isinstance(results, dict) and 'results' in results:
            results = results['results']
        return None, results
    finally:
        lock_path = os.path.join(os.path.dirname(sc_path), f'.~{os.path.basename(sc_path)}.lock')
        for p in (script_path, out_path, lock_path):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def approx(actual, expected, tol=0.25):
    return abs(actual - expected) <= tol


def check_design(sc_path, settings=None):
    settings = settings or {}
    halves = tuple(settings.get('_HALVES', ['L', 'R']))
    cli = find_solidcraft_cli()
    datums = load_layout_datums()
    pvals = {k: v[0] for k, v in resolve_parameter_values(settings).items()}
    gates = Gates()

    print(f'== SolidCraft B-rep gates ({os.path.basename(sc_path)}) ==', flush=True)
    gates.check(
        'design file exists and is non-empty',
        os.path.isfile(sc_path) and os.path.getsize(sc_path) > 1024,
        sc_path,
    )

    eval_data, _ = run_cli_eval(cli, sc_path)
    bodies = {b['name']: b for b in eval_data.get('bodies', [])}
    timeline = eval_data.get('timeline', [])
    params = {p['name']: p for p in eval_data.get('params', []) if not p.get('model', False)}

    # 1. Timeline & parameter table checks
    tl_errors = [f"{t.get('name')}: {t.get('error')}" for t in timeline if t.get('error')]
    gates.check(
        'timeline has zero feature errors',
        len(tl_errors) == 0,
        f'{len(timeline)} features, {len(tl_errors)} errors',
    )

    expected_param_names = [p[0] for p in CASE_PARAMETERS]
    missing_params = [n for n in expected_param_names if n not in params]
    param_errors = [n for n, p in params.items() if p.get('error')]
    gates.check(
        'all [case] settings present as user parameters',
        not missing_params and not param_errors,
        f'{len(expected_param_names) - len(missing_params)}/{len(expected_param_names)} user params, {len(param_errors)} errors',
    )

    # 2. Expected bodies & watertight closure
    has_display = pvals['display_window'] >= 0.5
    left_parts = ['case_L', 'palm_L', 'cover_case_L', 'cover_palm_L'] + (['display_plate_L'] if has_display else [])
    right_parts = ['case_R', 'palm_R', 'cover_case_R', 'cover_palm_R'] + (['display_plate_R'] if has_display else [])
    expected_bodies = []
    if 'L' in halves:
        expected_bodies += left_parts
    if 'R' in halves:
        expected_bodies += right_parts

    for bname in expected_bodies:
        b = bodies.get(bname)
        shells = b.get('kernel', {}).get('shells', 1) if b else 0
        min_vol = 500.0 if bname.startswith('display_plate_') else 1000.0
        ok = b is not None and bool(b.get('closed')) and shells == 1 and b.get('volume_mm3', 0) > min_vol
        info = (
            f"closed={b.get('closed')}, shells={shells}, faces={b.get('faces')}, vol={b.get('volume_mm3', 0):.0f} mm3"
            if b
            else 'MISSING'
        )
        gates.check(f'body {bname}: single closed B-rep solid', ok, info)

    extra_bodies = [n for n in bodies if n not in expected_bodies]
    gates.check(
        'exact body count (no unconsumed helper bodies)',
        len(extra_bodies) == 0 and len(bodies) == len(expected_bodies),
        f'{len(bodies)}/{len(expected_bodies)} bodies' + (f', extra={extra_bodies}' if extra_bodies else ''),
    )

    # 3. Critical dimensions & fits (Left half when present)
    if 'L' in halves and all(k in bodies for k in ('case_L', 'palm_L', 'cover_case_L', 'cover_palm_L')):
        case_b = bodies['case_L']['bbox']
        palm_b = bodies['palm_L']['bbox']
        ccov_b = bodies['cover_case_L']['bbox']
        pcov_b = bodies['cover_palm_L']['bbox']

        exp_pinky_x = datums['well_min_x0'] - pvals['key_clearance'] - pvals['pinky_margin']
        tnx, tny = datums['thumb_n']
        tsd = datums['thumb_side_d0'] + pvals['key_clearance'] + pvals['thumb_margin']
        exp_shelf_x = max(datums['well_max_x0'] + 40.61 + pvals['key_clearance'], tsd / tnx)
        exp_palm_front_y = datums['lowest_key_y0'] - pvals['palm_length']
        exp_seam_y = datums['openings_min_y0'] - pvals['key_clearance'] - pvals['split_offset']
        exp_back_y = datums['back_peak_y0'] + pvals['back_margin']
        exp_cov_t = pvals['cover_thickness']
        exp_cov_clr = pvals['cover_clearance']
        exp_rail_top = exp_cov_t + pvals['battery_slot'] + 2.75 + 1.6 + pvals['rail_clearance'] + 1.5

        gates.check(
            'outer pinky X matches well_min_x0 - clearance - pinky_margin',
            approx(case_b['min'][0], exp_pinky_x, 0.25) and approx(palm_b['min'][0], exp_pinky_x, 0.25),
            f"case={case_b['min'][0]:.2f}, palm={palm_b['min'][0]:.2f}, expected={exp_pinky_x:.2f} mm",
        )
        gates.check(
            'inner shelf X matches expected shelf wall',
            approx(case_b['max'][0], exp_shelf_x, 0.25),
            f"measured={case_b['max'][0]:.2f}, expected={exp_shelf_x:.2f} mm",
        )
        gates.check(
            'palm front Y matches lowest_key_y0 - palm_length',
            approx(palm_b['min'][1], exp_palm_front_y, 0.25),
            f"measured={palm_b['min'][1]:.2f}, expected={exp_palm_front_y:.2f} mm",
        )
        gates.check(
            'back wall Y matches back_peak_y0 + back_margin',
            approx(case_b['max'][1], exp_back_y, 0.6),
            f"measured={case_b['max'][1]:.2f}, expected={exp_back_y:.2f} mm",
        )
        gates.check(
            'case/palm split seam Y matches openings_min_y0 - split_offset',
            approx(case_b['min'][1], exp_seam_y, 0.15) and approx(palm_b['max'][1], exp_seam_y, 0.15),
            f"case_min_y={case_b['min'][1]:.2f}, palm_max_y={palm_b['max'][1]:.2f}, expected={exp_seam_y:.2f} mm",
        )
        gates.check(
            'all 4 parts rest flat on Z = 0 desk plane',
            all(approx(b['min'][2], 0.0, 0.02) for b in (case_b, palm_b, ccov_b, pcov_b)),
            f"z_mins={[round(b['min'][2], 3) for b in (case_b, palm_b, ccov_b, pcov_b)]}",
        )
        gates.check(
            'palm cover thickness matches cover_thickness',
            approx(pcov_b['max'][2], exp_cov_t, 0.03),
            f"measured={pcov_b['max'][2]:.2f}, expected={exp_cov_t:.2f} mm",
        )
        gates.check(
            'controller rail top Z matches cover + battery + PCB + rail',
            approx(ccov_b['max'][2], exp_rail_top, 0.05),
            f"measured={ccov_b['max'][2]:.2f}, expected={exp_rail_top:.2f} mm",
        )
        seam_cov_gap = ccov_b['min'][1] - pcov_b['max'][1]
        gates.check(
            'cover seam gap matches cover_clearance',
            approx(seam_cov_gap, exp_cov_clr, 0.03),
            f'measured={seam_cov_gap:.3f}, expected={exp_cov_clr:.3f} mm',
        )
        wall_cov_inset = ccov_b['min'][0] - case_b['min'][0]
        exp_inset = pvals['wall_thickness'] + exp_cov_clr
        gates.check(
            'cover perimeter inset matches wall_thickness + cover_clearance',
            approx(wall_cov_inset, exp_inset, 0.05),
            f'measured={wall_cov_inset:.3f}, expected={exp_inset:.3f} mm',
        )

    # 4. Component hierarchy, BOM, interference, hole inspection & live parametric rebuild checks
    interf_scope = left_parts if 'L' in halves else right_parts
    if 'L' in halves and 'R' in halves and 'case_L' in bodies and 'case_R' in bodies:
        lr_gap = bodies['case_R']['bbox']['min'][0] - bodies['case_L']['bbox']['max'][0]
        gates.check(
            'left and right halves cleanly separated across SymmetryPlane',
            lr_gap > 10.0,
            f'gap={lr_gap:.1f} mm',
        )

    check_cmds = [
        {'command': 'component.list', 'params': {'compact': True, 'bodies': True}},
        {'command': 'assembly.bom', 'params': {}},
        {'command': 'inspect.interference', 'params': {'bodies': interf_scope}},
    ]
    if 'L' in halves:
        for bname in ('case_L', 'palm_L', 'cover_case_L', 'cover_palm_L'):
            check_cmds.append({'command': 'inspect.holes', 'params': {'body': bname}})

    new_pl = min(100.0, pvals['palm_length'] + 8.0) if pvals['palm_length'] <= 92.0 else pvals['palm_length'] - 8.0
    new_pm = pvals['pinky_margin'] + 4.0 if pvals['pinky_margin'] <= 26.0 else pvals['pinky_margin'] - 4.0
    new_ct = min(4.5, pvals['cover_thickness'] + 0.6) if pvals['cover_thickness'] <= 4.0 else pvals['cover_thickness'] - 0.6
    new_so = pvals['split_offset'] + 3.0 if pvals['split_offset'] <= 17.0 else pvals['split_offset'] - 3.0

    check_cmds.extend(
        [
            {
                'command': 'parameters.change',
                'params': {
                    'changes': {
                        'palm_length': f'{new_pl:g} mm',
                        'pinky_margin': f'{new_pm:g} mm',
                        'cover_thickness': f'{new_ct:g} mm',
                        'split_offset': f'{new_so:g} mm',
                    }
                },
            },
            {'command': 'inspect.measure', 'params': {}},
            {'command': 'inspect.interference', 'params': {'bodies': interf_scope}},
        ]
    )

    _, step_results = run_cli_eval(cli, sc_path, check_cmds)
    idx = 0
    comp_tree = step_results[idx]
    bom_data = step_results[idx + 1]
    interf0 = step_results[idx + 2]
    idx += 3

    comps_list = comp_tree.get('components', [])
    comps_by_id = {c['id']: c for c in comps_list}
    comps_by_name = {c['name']: c for c in comps_list}
    root_comp = comps_by_id.get(0, {})
    root_bodies = root_comp.get('bodies', [])
    gates.check(
        'root assembly holds zero loose bodies',
        len(root_bodies) == 0,
        f'root bodies={root_bodies}',
    )

    expected_groups = []
    if 'L' in halves:
        expected_groups.append(('Left Half', left_parts))
    if 'R' in halves:
        expected_groups.append(('Right Half', right_parts))

    for gname, gparts in expected_groups:
        gcomp = comps_by_name.get(gname)
        g_ok = gcomp is not None and gcomp.get('parent') == 0 and len(gcomp.get('bodies', [])) == 0
        gates.check(
            f'sub-assembly component "{gname}" under root',
            g_ok,
            f"id={gcomp.get('id') if gcomp else None}, children={len(gcomp.get('children', [])) if gcomp else 0}",
        )
        gid = gcomp.get('id') if gcomp else -1
        bad_parts = [
            pname
            for pname in gparts
            if pname not in comps_by_name
            or comps_by_name[pname].get('parent') != gid
            or comps_by_name[pname].get('bodies') != [pname]
        ]
        gates.check(
            f'"{gname}": each part isolated in its own component',
            len(bad_parts) == 0,
            f'{len(gparts) - len(bad_parts)}/{len(gparts)} part components'
            + (f', invalid={bad_parts}' if bad_parts else ''),
        )

    bom_rows = bom_data.get('rows', [])
    bom_defs = sorted(r.get('definition', '') for r in bom_rows)
    gates.check(
        'assembly BOM lists every part component (phantom groups excluded)',
        bom_defs == sorted(expected_bodies) and bom_data.get('total_occurrences') == len(expected_bodies),
        f"{len(bom_rows)} BOM items, {bom_data.get('total_occurrences')} occurrences",
    )

    ov_count0 = interf0.get('count', len(interf0.get('interferences', [])))
    gates.check('zero interference between all assembled parts', ov_count0 == 0, f'overlaps={ov_count0}')

    if 'L' in halves:
        holes_by_body = {}
        for bname in ('case_L', 'palm_L', 'cover_case_L', 'cover_palm_L'):
            holes_by_body[bname] = step_results[idx].get('holes', [])
            idx += 1

        exp_cs_d = pvals['screw_hole']
        exp_ins_d = max(3.0, pvals['insert_diameter'] - 0.15)
        for cov_name in ('cover_case_L', 'cover_palm_L'):
            hs = [h for h in holes_by_body[cov_name] if approx(h.get('diameter', 0), exp_cs_d, 0.12)]
            gates.check(
                f'{cov_name}: 4 M3 clearance holes (Ø{exp_cs_d:g} mm)',
                len(hs) == 4,
                f'found {len(hs)} holes at Ø{exp_cs_d:g} mm',
            )

        for part_name in ('case_L', 'palm_L'):
            ins_hs = [h for h in holes_by_body[part_name] if approx(h.get('diameter', 0), exp_ins_d, 0.12)]
            bolt_hs = [
                h
                for h in holes_by_body[part_name]
                if approx(h.get('diameter', 0), exp_cs_d, 0.12) and abs(h.get('axis', [0, 0, 1])[1]) > 0.9
            ]
            gates.check(
                f'{part_name}: 4 M3 heat-set insert bores (Ø{exp_ins_d:.2f} mm)',
                len(ins_hs) >= 4,
                f'found {len(ins_hs)} insert bores',
            )
            gates.check(
                f'{part_name}: 2 horizontal M3 seam bolt bores (Ø{exp_cs_d:g} mm)',
                len(bolt_hs) >= 2,
                f'found {len(bolt_hs)} horizontal bolt bores',
            )

        usb_hs = [
            h
            for h in holes_by_body['case_L']
            if approx(h.get('diameter', 0), 3.0, 0.12) and abs(h.get('axis', [0, 0, 1])[1]) > 0.9
        ]
        gates.check(
            'case_L: 2 back-wall #4-40 USB-C mounting holes (Ø3.0 mm)',
            len(usb_hs) >= 2,
            f'found {len(usb_hs)} back-wall Ø3.0 mm holes',
        )

    param_chg = step_results[idx]
    meas_after = step_results[idx + 1]
    interf_after = step_results[idx + 2]

    after_bodies = {b['name']: b for b in meas_after.get('bodies', [])}
    all_closed_after = all(after_bodies.get(b, {}).get('closed') for b in expected_bodies)
    ov_after = interf_after.get('count', len(interf_after.get('interferences', [])))
    gates.check(
        'parametric rebuild: all bodies closed and zero interference',
        all_closed_after and ov_after == 0,
        f"recomputed={param_chg.get('recomputed')}, closed={all_closed_after}, overlaps={ov_after}",
    )

    if 'L' in halves and 'palm_L' in after_bodies and 'case_L' in after_bodies:
        dy_palm = after_bodies['palm_L']['bbox']['min'][1] - bodies['palm_L']['bbox']['min'][1]
        exp_dy_palm = -(new_pl - pvals['palm_length'])
        dx_pinky = after_bodies['case_L']['bbox']['min'][0] - bodies['case_L']['bbox']['min'][0]
        exp_dx_pinky = -(new_pm - pvals['pinky_margin'])
        dz_cov = after_bodies['cover_palm_L']['bbox']['max'][2] - bodies['cover_palm_L']['bbox']['max'][2]
        exp_dz_cov = new_ct - pvals['cover_thickness']
        dy_seam = after_bodies['case_L']['bbox']['min'][1] - bodies['case_L']['bbox']['min'][1]
        exp_dy_seam = -(new_so - pvals['split_offset'])

        gates.check(
            'parametric rebuild: palm_length shifts front Y exactly',
            approx(dy_palm, exp_dy_palm, 0.1),
            f'delta={dy_palm:+.2f} mm, expected={exp_dy_palm:+.2f} mm',
        )
        gates.check(
            'parametric rebuild: pinky_margin shifts outer X exactly',
            approx(dx_pinky, exp_dx_pinky, 0.1),
            f'delta={dx_pinky:+.2f} mm, expected={exp_dx_pinky:+.2f} mm',
        )
        gates.check(
            'parametric rebuild: cover_thickness updates cover & key_lift',
            approx(dz_cov, exp_dz_cov, 0.05),
            f'cover_dz={dz_cov:+.2f} mm, expected={exp_dz_cov:+.2f} mm',
        )
        gates.check(
            'parametric rebuild: split_offset shifts seam Y exactly',
            approx(dy_seam, exp_dy_seam, 0.1),
            f'seam_dy={dy_seam:+.2f} mm, expected={exp_dy_seam:+.2f} mm',
        )

    print(
        'GATES: %s (%d passed, %d failed)'
        % ('FAIL' if gates.failed else 'ALL PASS', gates.passed, gates.failed),
        flush=True,
    )
    return gates.failed


def main(argv=None):
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    sc_path = os.path.abspath(args[0])
    settings = {}
    if len(args) > 1 and os.path.isfile(args[1]):
        with open(args[1], encoding='utf-8') as f:
            settings = json.load(f)
    failed = check_design(sc_path, settings)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
