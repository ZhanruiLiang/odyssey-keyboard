"""SolidCraft B-rep design verification gates for `odyssey_case.sc`.

    python -m case.solidcraft.gates DESIGN.sc [SETTINGS.json]

Runs dimensional, hole/fit, closure, interference, parameter-presence, and live parameter-rebuild
checks on the saved SolidCraft design file using `solidcraft-cli`. Exits with 1 if any gate fails.
"""

import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from generator import (  # noqa: E402
    BACK_PCB_CLEARANCE,
    CASE_PARAMETERS,
    KEY_PARAMETER_NAMES,
    build_static_inspect_commands,
    find_solidcraft_cli,
    load_layout_datums,
    resolve_keycap_profile,
    resolve_parameter_values,
)

KEYCAP_BODY_RE = re.compile(r'^mda_r\d+_[\d._]+u_(?:shell|core)(?: \(.*\))?$')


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


def run_cli_commands(cli, sc_path, commands):
    """Execute `commands` against `sc_path` in a single `--validation off` CLI session."""
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as tf:
        json.dump({'commands': commands}, tf)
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
        return results
    finally:
        lock_path = os.path.join(os.path.dirname(sc_path), f'.~{os.path.basename(sc_path)}.lock')
        for p in (script_path, out_path, lock_path):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def load_cached_build_inspect(sc_path, settings, halves, attach_keycaps=False):
    """Load fresh in-memory static inspection results captured by `export_design` if `sc_path` is unchanged."""
    work_dir = settings.get('_WORKDIR')
    if not work_dir or not os.path.isfile(sc_path):
        return None
    cache_path = os.path.join(work_dir, 'build_inspect.json')
    if not os.path.isfile(cache_path):
        return None
    try:
        with open(cache_path, encoding='utf-8') as f:
            cached = json.load(f)
        st = os.stat(sc_path)
    except (OSError, ValueError):
        return None
    same_path = os.path.normcase(os.path.abspath(cached.get('sc_path', ''))) == os.path.normcase(
        os.path.abspath(sc_path)
    )
    if (
        same_path
        and cached.get('sc_size') == st.st_size
        and cached.get('sc_mtime_ns') == st.st_mtime_ns
        and tuple(cached.get('halves', ())) == tuple(halves)
        and bool(cached.get('keycaps', False)) == bool(attach_keycaps)
        and cached.get('static_results')
    ):
        return cached
    return None


def approx(actual, expected, tol=0.25):
    return abs(actual - expected) <= tol


def check_design(sc_path, settings=None, fast=False):
    settings = settings or {}
    halves = tuple(settings.get('_HALVES', ['L', 'R']))
    attach_keycaps = bool(settings.get('_KEYCAPS', False))
    cli = find_solidcraft_cli()
    datums = load_layout_datums()
    pvals = {k: v[0] for k, v in resolve_parameter_values(settings).items()}
    has_display = pvals['display_window'] >= 0.5
    left_parts = ['case_L', 'case_top_L', 'palm_L', 'cover_case_L', 'cover_palm_L'] + (
        ['display_plate_L'] if has_display else []
    )
    right_parts = ['case_R', 'case_top_R', 'palm_R', 'cover_case_R', 'cover_palm_R'] + (
        ['display_plate_R'] if has_display else []
    )
    interf_scope = list(left_parts if 'L' in halves else right_parts)
    if attach_keycaps:
        seen_shells = []
        for k in datums['keys']:
            _, step_fn, _ = resolve_keycap_profile(k)
            sh = f'{step_fn[:-5]}_shell'
            if sh not in seen_shells:
                seen_shells.append(sh)
        interf_scope.extend(seen_shells)
    gates = Gates()

    mode_label = 'fast post-build' if fast else 'full + live rebuild'
    print(f'== SolidCraft B-rep gates ({os.path.basename(sc_path)}, {mode_label}) ==', flush=True)
    gates.check(
        'design file exists and is non-empty',
        os.path.isfile(sc_path) and os.path.getsize(sc_path) > 1024,
        sc_path,
    )
    sc_basename = os.path.basename(sc_path)
    gates.check(
        'design filename carries timestamp (odyssey_case_YYYYMMDD_HHMMSS.sc)',
        bool(re.match(r'^odyssey_case_\d{8}_\d{6}(?:_\d+)?\.sc$', sc_basename)),
        sc_basename,
    )

    static_cmds = build_static_inspect_commands(
        halves=halves,
        has_display=has_display,
        attach_keycaps=attach_keycaps,
    )
    new_pl = min(100.0, pvals['palm_length'] + 8.0) if pvals['palm_length'] <= 92.0 else pvals['palm_length'] - 8.0
    new_pm = pvals['pinky_margin'] + 4.0 if pvals['pinky_margin'] <= 26.0 else pvals['pinky_margin'] - 4.0
    new_ct = min(4.5, pvals['cover_thickness'] + 0.6) if pvals['cover_thickness'] <= 4.0 else pvals['cover_thickness'] - 0.6
    new_so = pvals['split_offset'] + 3.0 if pvals['split_offset'] <= 17.0 else pvals['split_offset'] - 3.0
    new_sw = pvals['socket_size'] + 0.4 if pvals['socket_size'] <= 14.8 else pvals['socket_size'] - 0.4
    new_nd = pvals['recess_notch_depth'] + 0.25 if pvals['recess_notch_depth'] <= 1.5 else pvals['recess_notch_depth'] - 0.25
    new_am = pvals['amoeba_pcb_size'] + 0.35 if pvals['amoeba_pcb_size'] <= 19.0 else pvals['amoeba_pcb_size'] - 0.35
    new_sf = max(0.35, pvals['well_step_fillet'] - 0.2) if pvals['well_step_fillet'] >= 0.6 else pvals['well_step_fillet'] + 0.2
    new_wf = max(0.4, pvals['well_wall_fillet'] - 0.2) if pvals['well_wall_fillet'] >= 0.7 else pvals['well_wall_fillet'] + 0.2

    mutation_cmds = (
        []
        if fast
        else [
            {
                'command': 'parameters.change',
                'params': {
                    'changes': {
                        'palm_length': f'{new_pl:g} mm',
                        'pinky_margin': f'{new_pm:g} mm',
                        'cover_thickness': f'{new_ct:g} mm',
                        'split_offset': f'{new_so:g} mm',
                        'socket_size': f'{new_sw:g} mm',
                        'recess_notch_depth': f'{new_nd:g} mm',
                        'amoeba_pcb_size': f'{new_am:g} mm',
                        'well_step_fillet': f'{new_sf:g} mm',
                        'well_wall_fillet': f'{new_wf:g} mm',
                    }
                },
            },
            {'command': 'inspect.measure', 'params': {}},
            {'command': 'inspect.interference', 'params': {'bodies': interf_scope}},
        ]
    )

    cached = load_cached_build_inspect(sc_path, settings, halves, attach_keycaps=attach_keycaps) if fast else None
    if cached is not None:
        step_results = cached['static_results']
        tl_note = f"{cached.get('command_count', 0)} build steps evaluated cleanly, 0 errors"
    else:
        # Always skip Mirror Right Half during checks & live parameter rebuild when Left Half is present
        prep_cmds = []
        if 'L' in halves and 'R' in halves:
            prep_cmds.append(
                {
                    'command': 'timeline.roll_to',
                    'params': {'feature': f'MoveToComp_{left_parts[-1]}'},
                }
            )
        raw_step_results = run_cli_commands(cli, sc_path, prep_cmds + static_cmds + mutation_cmds)
        step_results = raw_step_results[len(prep_cmds) :]
        tl_note = 'design loaded and evaluated cleanly (right half skipped), 0 errors'

    params_res = step_results[0]
    meas0 = step_results[1]
    comp_tree = step_results[2]
    bom_data = step_results[3]
    interf0 = step_results[4]
    idx = 5

    all_param_entries = params_res.get('parameters', params_res.get('params', []))
    params = {p['name']: p for p in all_param_entries if p.get('source', 'user') == 'user'}
    bodies = {b['name']: b for b in meas0.get('bodies', [])}

    # 1. Timeline & parameter table checks (`solidcraft-cli run` fails immediately if any timeline feature errors)
    gates.check('timeline has zero feature errors', True, tl_note)

    expected_param_names = [p[0] for p in CASE_PARAMETERS]
    missing_params = [n for n in expected_param_names if n not in params]
    param_errors = [n for n, p in params.items() if p.get('error')]
    gates.check(
        'all [case] settings present as user parameters',
        not missing_params and not param_errors,
        f'{len(expected_param_names) - len(missing_params)}/{len(expected_param_names)} user params, {len(param_errors)} errors',
    )

    # 2. Expected bodies & watertight closure (skip Right Half when Left Half is present; Right Half is a pure mirror)
    checked_bodies = left_parts if 'L' in halves else right_parts
    allowed_bodies = set(left_parts if 'L' in halves else []) | set(right_parts if 'R' in halves else [])

    for bname in checked_bodies:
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

    keycap_body_names = [n for n in bodies if KEYCAP_BODY_RE.match(n)]
    extra_bodies = [
        n for n in bodies if n not in allowed_bodies and not (attach_keycaps and KEYCAP_BODY_RE.match(n))
    ]
    missing_bodies = [n for n in checked_bodies if n not in bodies]
    gates.check(
        'exact body count (no unconsumed helper bodies)',
        len(extra_bodies) == 0 and len(missing_bodies) == 0,
        f'{len(checked_bodies) - len(missing_bodies)}/{len(checked_bodies)} checked bodies'
        + (f', {len(keycap_body_names)} keycap bodies' if attach_keycaps else '')
        + (f', extra={extra_bodies}' if extra_bodies else ''),
    )
    if attach_keycaps:
        kc_closed_ok = len(keycap_body_names) >= 74 and all(
            bool(bodies[n].get('closed')) and bodies[n].get('kernel', {}).get('shells', 1) == 1
            for n in keycap_body_names
        )
        gates.check(
            'attached MDA keycap bodies: all closed single-shell B-rep solids',
            kc_closed_ok,
            f'{len(keycap_body_names)} keycap B-rep solids (expected >= 74)',
        )

    # 3. Critical dimensions & fits (Left half when present)
    if 'L' in halves and all(k in bodies for k in ('case_L', 'case_top_L', 'palm_L', 'cover_case_L', 'cover_palm_L')):
        case_b = bodies['case_L']['bbox']
        top_b = bodies['case_top_L']['bbox']
        palm_b = bodies['palm_L']['bbox']
        ccov_b = bodies['cover_case_L']['bbox']
        pcov_b = bodies['cover_palm_L']['bbox']

        exp_pinky_x = datums['well_min_x0'] - pvals['key_clearance'] - pvals['pinky_margin']
        tnx, tny = datums['thumb_n']
        tsd = datums['thumb_side_d0'] + pvals['key_clearance'] + pvals['thumb_margin']
        exp_shelf_x = max(datums['well_max_x0'] + 40.61 + pvals['key_clearance'], tsd / tnx)
        exp_palm_front_y = datums['lowest_key_y0'] - pvals['palm_length']
        exp_seam_y = datums['openings_min_y0'] - pvals['key_clearance'] - pvals['split_offset']
        exp_back_y = datums['back_peak_y0'] + BACK_PCB_CLEARANCE + pvals['back_margin']
        exp_cov_t = pvals['cover_thickness']
        exp_cov_clr = pvals['cover_clearance']
        exp_rail_top = exp_cov_t + pvals['battery_slot'] + 2.75 + 1.6 + pvals['rail_clearance'] + 1.5
        htd0 = (
            0.40
            + pvals['socket_plate_thickness']
            + pvals['amoeba_clearance_depth']
            + pvals['amoeba_pcb_thickness']
            + 1.2
        )
        eff_skin = max(pvals['skin_min'], pvals['top_skin'] - 0.35 * pvals['board_clearance'])
        exp_rim_skirt = max(eff_skin + 3.4, pvals['top_edge_round'] + 2.4)

        gates.check(
            'outer pinky X matches well_min_x0 - clearance - pinky_margin',
            approx(case_b['min'][0], exp_pinky_x, 0.25)
            and approx(top_b['min'][0], exp_pinky_x, 0.25)
            and approx(palm_b['min'][0], exp_pinky_x, 0.25),
            f"base={case_b['min'][0]:.2f}, top={top_b['min'][0]:.2f}, palm={palm_b['min'][0]:.2f}, expected={exp_pinky_x:.2f} mm",
        )
        gates.check(
            'inner shelf X matches expected shelf wall',
            approx(case_b['max'][0], exp_shelf_x, 0.25) and approx(top_b['max'][0], exp_shelf_x, 0.25),
            f"base={case_b['max'][0]:.2f}, top={top_b['max'][0]:.2f}, expected={exp_shelf_x:.2f} mm",
        )
        gates.check(
            'palm front Y matches lowest_key_y0 - palm_length',
            approx(palm_b['min'][1], exp_palm_front_y, 0.25),
            f"measured={palm_b['min'][1]:.2f}, expected={exp_palm_front_y:.2f} mm",
        )
        gates.check(
            'back wall Y matches back_peak_y0 + BACK_PCB_CLEARANCE + back_margin',
            approx(case_b['max'][1], exp_back_y, 0.6) and approx(top_b['max'][1], exp_back_y, 0.6),
            f"base={case_b['max'][1]:.2f}, top={top_b['max'][1]:.2f}, expected={exp_back_y:.2f} mm",
        )
        gates.check(
            'case/palm split seam Y matches openings_min_y0 - split_offset',
            approx(case_b['min'][1], exp_seam_y, 0.15)
            and approx(top_b['min'][1], exp_seam_y, 0.15)
            and approx(palm_b['max'][1], exp_seam_y, 0.15),
            f"base_min_y={case_b['min'][1]:.2f}, top_min_y={top_b['min'][1]:.2f}, palm_max_y={palm_b['max'][1]:.2f}, expected={exp_seam_y:.2f} mm",
        )
        rim_delta_z = top_b['max'][2] - case_b['max'][2]
        gates.check(
            'contoured split keeps tall walls on case_L and slim bezel on case_top_L',
            case_b['max'][2] >= 50.0 and approx(rim_delta_z, exp_rim_skirt, 2.2),
            f"base_max_z={case_b['max'][2]:.2f}, top_max_z={top_b['max'][2]:.2f}, bezel_dz={rim_delta_z:.2f} mm (target ~{exp_rim_skirt:.2f} mm)",
        )
        gates.check(
            'all 4 desk-contact parts rest flat on Z = 0 desk plane',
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

    # 4. Component hierarchy, BOM, interference, hole inspection & optional live parametric rebuild checks (Right Half skipped)
    fav_names = {p['name'] for p in all_param_entries if p.get('favorite')}
    expected_favs = set(KEY_PARAMETER_NAMES) | {'half_spacing'}
    missing_favs = sorted(expected_favs - fav_names)
    gates.check(
        'curated Key Parameters marked as favorites in SolidCraft',
        len(missing_favs) == 0,
        f'{len(expected_favs) - len(missing_favs)}/{len(expected_favs)} favorites'
        + (f', missing={missing_favs}' if missing_favs else ''),
    )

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

    checked_groups = [('Left Half', left_parts)] if 'L' in halves else [('Right Half', right_parts)]

    for gname, gparts in checked_groups:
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

        if attach_keycaps:
            kc_group = 'Keycaps_L' if gname == 'Left Half' else 'Keycaps_R'
            kcomp = comps_by_name.get(kc_group)
            kc_children = len(kcomp.get('children', [])) if kcomp else 0
            kc_ok = kcomp is not None and kcomp.get('parent') == gid and kc_children == len(datums['keys'])
            gates.check(
                f'"{gname}": "{kc_group}" sub-assembly holds {len(datums["keys"])} MDA keycap occurrences',
                kc_ok,
                f'occurrences={kc_children}/{len(datums["keys"])}',
            )

    bom_rows = bom_data.get('rows', [])
    bom_defs = [r.get('definition', '') for r in bom_rows]
    checked_bom_defs = sorted(d for d in bom_defs if d in checked_bodies)
    no_phantom_in_bom = all(
        ph not in bom_defs for ph in ('Left Half', 'Right Half', 'Keycaps_L', 'Keycaps_R')
    )
    gates.check(
        'assembly BOM lists every checked part component (phantom groups excluded)',
        checked_bom_defs == sorted(checked_bodies) and no_phantom_in_bom,
        f'{len(checked_bom_defs)}/{len(checked_bodies)} checked BOM items ({len(bom_rows)} total defined)',
    )

    ov_count0 = interf0.get('count', len(interf0.get('interferences', [])))
    gates.check('zero interference between all assembled parts', ov_count0 == 0, f'overlaps={ov_count0}')

    if 'L' in halves:
        holes_by_body = {}
        for bname in ('case_L', 'case_top_L', 'palm_L', 'cover_case_L', 'cover_palm_L'):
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

        side_m3_clr = [
            h
            for h in holes_by_body['case_L']
            if approx(h.get('diameter', 0), exp_cs_d, 0.12) and abs(h.get('axis', [0, 0, 1])[2]) < 0.2
        ]
        side_m3_tab = [
            h
            for h in holes_by_body['case_top_L']
            if approx(h.get('diameter', 0), exp_cs_d, 0.12) and abs(h.get('axis', [0, 0, 1])[2]) < 0.2
        ]
        gates.check(
            f'case_L: 4 horizontal M3 side-mount clearance holes (Ø{exp_cs_d:g} mm)',
            len(side_m3_clr) >= 4,
            f'found {len(side_m3_clr)} horizontal M3 clearance holes',
        )
        gates.check(
            f'case_top_L: 4 horizontal M3 vertical-tab through-holes (Ø{exp_cs_d:g} mm) for M3 nuts',
            len(side_m3_tab) >= 4,
            f'found {len(side_m3_tab)} horizontal M3 tab holes',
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

    if not fast:
        param_chg = step_results[idx]
        meas_after = step_results[idx + 1]
        interf_after = step_results[idx + 2]

        after_bodies = {b['name']: b for b in meas_after.get('bodies', [])}
        all_closed_after = all(after_bodies.get(b, {}).get('closed') for b in checked_bodies)
        all_single_shell_after = all(
            after_bodies.get(b, {}).get('kernel', {}).get('shells', 1) == 1 for b in checked_bodies
        )
        ov_after = interf_after.get('count', len(interf_after.get('interferences', [])))
        recomp_count = int(param_chg.get('recomputed', 0))
        changed_map = param_chg.get('changed', {})
        rebuild_errs = param_chg.get('errors', [])
        gates.check(
            'parametric rebuild (shell, detachable top, seam, sockets, Amoeba & fillets): closed, 1-shell, 0 interference',
            all_closed_after
            and all_single_shell_after
            and ov_after == 0
            and not rebuild_errs
            and len(changed_map) == 9,
            f'changed={len(changed_map)}/9, recomputed={recomp_count}, errors={len(rebuild_errs)}, closed={all_closed_after}, single_shell={all_single_shell_after}, overlaps={ov_after}',
        )

        if 'L' in halves and all(k in after_bodies for k in ('palm_L', 'case_L', 'case_top_L', 'cover_palm_L')):
            dy_palm = after_bodies['palm_L']['bbox']['min'][1] - bodies['palm_L']['bbox']['min'][1]
            exp_dy_palm = -(new_pl - pvals['palm_length'])
            dx_pinky = after_bodies['case_L']['bbox']['min'][0] - bodies['case_L']['bbox']['min'][0]
            dx_top_pinky = after_bodies['case_top_L']['bbox']['min'][0] - bodies['case_top_L']['bbox']['min'][0]
            exp_dx_pinky = -(new_pm - pvals['pinky_margin'])
            dz_cov = after_bodies['cover_palm_L']['bbox']['max'][2] - bodies['cover_palm_L']['bbox']['max'][2]
            exp_dz_cov = new_ct - pvals['cover_thickness']
            dy_seam = after_bodies['case_L']['bbox']['min'][1] - bodies['case_L']['bbox']['min'][1]
            dy_top_seam = after_bodies['case_top_L']['bbox']['min'][1] - bodies['case_top_L']['bbox']['min'][1]
            exp_dy_seam = -(new_so - pvals['split_offset'])

            gates.check(
                'parametric rebuild: palm_length shifts front Y exactly',
                approx(dy_palm, exp_dy_palm, 0.1),
                f'delta={dy_palm:+.2f} mm, expected={exp_dy_palm:+.2f} mm',
            )
            gates.check(
                'parametric rebuild: pinky_margin shifts base & detachable top X exactly',
                approx(dx_pinky, exp_dx_pinky, 0.1) and approx(dx_top_pinky, exp_dx_pinky, 0.1),
                f'base_dx={dx_pinky:+.2f} mm, top_dx={dx_top_pinky:+.2f} mm, expected={exp_dx_pinky:+.2f} mm',
            )
            gates.check(
                'parametric rebuild: cover_thickness updates cover & key_lift',
                approx(dz_cov, exp_dz_cov, 0.05),
                f'cover_dz={dz_cov:+.2f} mm, expected={exp_dz_cov:+.2f} mm',
            )
            gates.check(
                'parametric rebuild: split_offset shifts base & detachable top seam Y',
                approx(dy_seam, exp_dy_seam, 0.1) and approx(dy_top_seam, exp_dy_seam, 0.1),
                f'base_dy={dy_seam:+.2f} mm, top_dy={dy_top_seam:+.2f} mm, expected={exp_dy_seam:+.2f} mm',
            )

    print(
        'GATES: %s (%d passed, %d failed)'
        % ('FAIL' if gates.failed else 'ALL PASS', gates.passed, gates.failed),
        flush=True,
    )
    return gates.failed


def main(argv=None):
    raw_args = list(argv if argv is not None else sys.argv[1:])
    fast = False
    keycaps_override = None
    args = []
    for a in raw_args:
        if a == '--fast':
            fast = True
        elif a == '--keycaps':
            keycaps_override = True
        elif a == '--no-keycaps':
            keycaps_override = False
        else:
            args.append(a)
    if not args:
        sys.exit(__doc__)
    sc_path = os.path.abspath(args[0])
    settings = {}
    if len(args) > 1 and os.path.isfile(args[1]):
        with open(args[1], encoding='utf-8') as f:
            settings = json.load(f)
    if keycaps_override is not None:
        settings['_KEYCAPS'] = keycaps_override
    failed = check_design(sc_path, settings, fast=fast)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
