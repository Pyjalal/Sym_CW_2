# -*- coding: utf-8 -*-
"""Run two WSP solvers side by side on the same instances.

    python compare.py --other ../Sym_CW_2-mashhood/wsp.py --only example
    python compare.py --other ../Sym_CW_2-mashhood/wsp.py --only instances/4-constraint-hard \
        --other-args "{\"workers\": 16, \"time_limit\": 60}" --tag hard-16w

Both solvers are timed the same way (wall clock around the Solver call) and
every answer is verified with the checker in test_solver.py. Writes
results/compare[-TAG].csv and results/compare[-TAG].md.
"""

import argparse
import csv
import importlib.util
import json
import os
import statistics
import sys
import time
from glob import glob

from benchmark import group_of, natural_key
from solver import Solver as our_solver
from solver import parse_instance
from test_solver import read_assignment, violations

ROOT = os.path.dirname(os.path.abspath(__file__))


def load_solver(path):
    """Import the Solver function of another implementation from its file."""
    path = os.path.abspath(path)
    sys.path.insert(0, os.path.dirname(path))
    spec = importlib.util.spec_from_file_location('other_solver', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.path.pop(0)
    return module.Solver


def run(solver, path, inst, kwargs):
    start = time.perf_counter()
    try:
        d = solver(path, **kwargs)
    except Exception as exc:  # a crash is a result worth recording
        return dict(sat='error: %s' % exc, unique='', ms=0, valid='')
    ms = int((time.perf_counter() - start) * 1000)
    valid = ''
    if d['sat'] == 'sat':
        pi = read_assignment(d['sol'], inst.n_steps)
        valid = 'yes' if None not in pi and not violations(inst, pi) else 'NO'
    unique = {'this is the only solution': 'yes',
              'other solutions exist': 'no'}.get(d['mul_sol'], '?' if d['sat'] == 'sat' else '')
    return dict(sat=d['sat'], unique=unique, ms=ms, valid=valid)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--other', required=True, help='path to the other solver file')
    ap.add_argument('--other-name', default='other')
    ap.add_argument('--other-args', default='{}',
                    help='JSON dict of keyword arguments for the other Solver')
    ap.add_argument('--only', default='',
                    help='only instances whose path contains one of these (comma-separated)')
    ap.add_argument('--exclude', default='',
                    help='skip instances whose path contains one of these (comma-separated)')
    ap.add_argument('--skip-ours', action='store_true',
                    help='do not run our solver (reuse an earlier run for it)')
    ap.add_argument('--tag', default='')
    args = ap.parse_args()

    other_solver = load_solver(args.other)
    other_kwargs = dict(silent=True, **json.loads(args.other_args))

    files = []
    for folder in ('instances', 'additional-examples'):
        files += glob(os.path.join(ROOT, folder, '**', '*.txt'), recursive=True)
    only = args.only.split(',')
    exclude = [e for e in args.exclude.split(',') if e]

    def wanted(f):
        rel = os.path.relpath(f, ROOT).replace('\\', '/')
        return (not f.endswith('-solution.txt') and any(o in rel for o in only)
                and not any(e in rel for e in exclude))

    files = sorted(filter(wanted, files), key=natural_key)

    rows = []
    for path in files:
        rel = os.path.relpath(path, ROOT).replace('\\', '/')
        inst = parse_instance(path)
        row = dict(instance=rel, group=group_of(rel), steps=inst.n_steps, users=inst.n_users)
        if not args.skip_ours:
            for key, value in run(our_solver, path, inst, dict(silent=True)).items():
                row['ours_' + key] = value
        for key, value in run(other_solver, path, inst, other_kwargs).items():
            row['other_' + key] = value
        if not args.skip_ours:
            agree = (row['ours_sat'], row['ours_unique']) == (row['other_sat'], row['other_unique'])
            row['agree'] = 'yes' if agree else 'NO'
        rows.append(row)
        print('%-45s ours %-5s %6s ms | %s %-7s %6s ms %s' % (
            rel, row.get('ours_sat', '-'), row.get('ours_ms', '-'), args.other_name,
            row['other_sat'], row['other_ms'],
            '' if row.get('agree', 'yes') == 'yes' else '<-- DIFFERENT'), flush=True)

    out_dir = os.path.join(ROOT, 'results')
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.join(out_dir, 'compare' + ('-' + args.tag if args.tag else ''))
    with open(stem + '.csv', 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    groups = {}
    for row in rows:
        groups.setdefault(row['group'], []).append(row)
    lines = ['Other solver: %s, called with %s.\n' % (args.other_name, args.other_args),
             '| Group | Instances | Ours mean ms | Ours max ms | %s mean ms | %s max ms '
             '| %s unfinished | Disagreements | Invalid answers |'
             % ((args.other_name,) * 3),
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for name, members in groups.items():
        ours = [m['ours_ms'] for m in members if 'ours_ms' in m] or [0]
        other = [m['other_ms'] for m in members]
        lines.append('| %s | %d | %.0f | %d | %.0f | %d | %d | %d | %d |' % (
            name, len(members), statistics.mean(ours), max(ours),
            statistics.mean(other), max(other),
            sum(m['other_sat'] not in ('sat', 'unsat') or m['other_unique'] == '?'
                for m in members),
            sum(m.get('agree') == 'NO' for m in members),
            sum('NO' in (m.get('ours_valid'), m['other_valid']) for m in members)))
    with open(stem + '.md', 'w') as f:
        f.write('\n'.join(lines) + '\n')
    print('\n' + '\n'.join(lines))


if __name__ == '__main__':
    main()
