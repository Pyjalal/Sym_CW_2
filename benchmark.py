# -*- coding: utf-8 -*-
"""Benchmark the WSP solver on the provided instances.

    python benchmark.py                      all instances, 3 runs each
    python benchmark.py --repeats 1 --only hard
    python benchmark.py --params "{\"max_presolve_iterations\": 1}" --tag fast

Writes results/benchmark[-TAG].csv (one row per instance, median time) and
results/benchmark[-TAG].md (a summary per group of instances).
"""

import argparse
import csv
import json
import os
import statistics
from glob import glob

from solver import Solver, parse_instance

ROOT = os.path.dirname(os.path.abspath(__file__))


def group_of(rel_path):
    """Group name used in the summary. The 19 main examples are split the way
    the appendix does: small, relatively large, and large."""
    folder, name = os.path.split(rel_path.replace('\\', '/'))
    if name.startswith('example'):
        number = int(name[len('example'):-4])
        return ('examples 1-8 (small)' if number <= 8 else
                'examples 9-15 (medium)' if number <= 15 else
                'examples 16-19 (large)')
    return folder


def natural_key(path):
    folder, name = os.path.split(path)
    digits = ''.join(c for c in name if c.isdigit())
    return folder, int(digits) if digits else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--repeats', type=int, default=3,
                    help='runs per instance; the median time is reported')
    ap.add_argument('--only', default='',
                    help='only instances whose path contains this text')
    ap.add_argument('--params', default='{}',
                    help='JSON dict of CP-SAT parameters to override')
    ap.add_argument('--workers', type=int, default=0,
                    help='number of CP-SAT workers (default: all cores)')
    ap.add_argument('--tag', default='', help='suffix for the output files')
    args = ap.parse_args()

    files = []
    for folder in ('instances', 'additional-examples'):
        files += glob(os.path.join(ROOT, folder, '**', '*.txt'), recursive=True)
    files = sorted((f for f in files if not f.endswith('-solution.txt')
                    and args.only in os.path.relpath(f, ROOT).replace('\\', '/')),
                   key=natural_key)

    rows = []
    for path in files:
        rel = os.path.relpath(path, ROOT).replace('\\', '/')
        inst = parse_instance(path)
        times = []
        for _ in range(args.repeats):
            d = Solver(path, silent=True, num_workers=args.workers,
                       solver_params=json.loads(args.params))
            times.append(int(d['exe_time'][:-2]))
        n_constraints = (len(inst.auth) + len(inst.sod) + len(inst.bod)
                         + len(inst.at_most_k) + len(inst.one_team))
        rows.append(dict(instance=rel, group=group_of(rel), steps=inst.n_steps,
                         users=inst.n_users, constraints=n_constraints,
                         sat=d['sat'],
                         unique={'this is the only solution': 'yes',
                                 'other solutions exist': 'no'}.get(d['mul_sol'], ''),
                         median_ms=int(statistics.median(times)),
                         min_ms=min(times), max_ms=max(times)))
        print('%-45s %-5s %7d ms' % (rel, d['sat'], rows[-1]['median_ms']), flush=True)

    out_dir = os.path.join(ROOT, 'results')
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.join(out_dir, 'benchmark' + ('-' + args.tag if args.tag else ''))
    with open(stem + '.csv', 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    lines = ['| Group | Instances | Sat | Unsat | Unique | Mean ms | Median ms | Max ms |',
             '|---|---:|---:|---:|---:|---:|---:|---:|']
    groups = {}
    for row in rows:
        groups.setdefault(row['group'], []).append(row)
    for name, members in groups.items():
        ms = [m['median_ms'] for m in members]
        lines.append('| %s | %d | %d | %d | %d | %.0f | %.0f | %d |' % (
            name, len(members),
            sum(m['sat'] == 'sat' for m in members),
            sum(m['sat'] == 'unsat' for m in members),
            sum(m['unique'] == 'yes' for m in members),
            statistics.mean(ms), statistics.median(ms), max(ms)))
    summary = '\n'.join(lines)
    with open(stem + '.md', 'w') as f:
        f.write('Median of %d run(s) per instance, CP-SAT parameters %s, workers %s.\n\n'
                % (args.repeats, args.params, args.workers or 'all cores'))
        f.write(summary + '\n')
    print('\n' + summary)
    print('\nwritten: %s.csv, %s.md' % (os.path.relpath(stem, ROOT), os.path.relpath(stem, ROOT)))


if __name__ == '__main__':
    main()
