# -*- coding: utf-8 -*-
"""Checks for the WSP solver. Run with:  python test_solver.py

1. Every provided instance is solved. The answer is checked against
   * an independent constraint checker (does the assignment really satisfy
     every constraint of the file?),
   * the sat/unsat verdict of the provided *-solution.txt file, if any,
   * the Sat/Unique table of the coursework appendix (examples 1-19),
   * a brute-force enumeration, when the instance is small enough.
2. Random small instances are compared with brute force, for both at-most-k
   encodings.
"""

import os
import random
import sys
import tempfile
from glob import glob
from itertools import product

import solver as wsp
from solver import Solver, parse_instance

ROOT = os.path.dirname(os.path.abspath(__file__))
INSTANCE_DIRS = ['instances', 'additional-examples']
BRUTE_FORCE_LIMIT = 300000  # largest search space enumerated exhaustively

# Appendix table: satisfiable examples, and those with exactly one solution.
TABLE_SAT = {1, 3, 5, 7, 9, 10, 11, 12, 16, 17}
TABLE_UNIQUE = {3, 5, 7}

ONLY = 'this is the only solution'
OTHERS = 'other solutions exist'


def violations(inst, pi):
    """Constraints of inst broken by the assignment pi (step -> user), checked
    straight from the definitions in the brief."""
    bad = []
    for s, u in enumerate(pi):
        if u in inst.auth and s not in inst.auth[u]:
            bad.append('authorisation: u%d on s%d' % (u + 1, s + 1))
    for a, b in inst.sod:
        if pi[a] == pi[b]:
            bad.append('separation-of-duty s%d s%d' % (a + 1, b + 1))
    for a, b in inst.bod:
        if pi[a] != pi[b]:
            bad.append('binding-of-duty s%d s%d' % (a + 1, b + 1))
    for k, steps in inst.at_most_k:
        if len({pi[s] for s in steps}) > k:
            bad.append('at-most-%d %s' % (k, steps))
    for steps, teams in inst.one_team:
        users = {pi[s] for s in steps}
        if not any(users <= set(team) for team in teams):
            bad.append('one-team %s' % steps)
    return bad


def read_assignment(lines, n_steps):
    """Turn ['s1: u3', ...] into a list of 0-based users indexed by step."""
    pi = [None] * n_steps
    for line in lines:
        step, user = line.replace(':', ' ').split()
        pi[int(step[1:]) - 1] = int(user[1:]) - 1
    return pi


def brute_force_count(inst, stop_at=2):
    """Number of solutions (capped at stop_at), or None if too large to try."""
    domains = [[u for u in range(inst.n_users)
                if u not in inst.auth or s in inst.auth[u]]
               for s in range(inst.n_steps)]
    size = 1
    for dom in domains:
        size *= len(dom)
        if size > BRUTE_FORCE_LIMIT:
            return None
    count = 0
    for pi in product(*domains):
        if not violations(inst, pi):
            count += 1
            if count >= stop_at:
                break
    return count


def check_result(inst, d, brute=True):
    """Problems with the solver output d for inst, as a list of strings."""
    problems = []
    if d['sat'] == 'sat':
        pi = read_assignment(d['sol'], inst.n_steps)
        if None in pi:
            problems.append('some step has no user')
        else:
            problems += violations(inst, pi)
        if d['mul_sol'] not in (ONLY, OTHERS):
            problems.append('bad mul_sol %r' % d['mul_sol'])
    elif d['sol'] or d['mul_sol']:
        problems.append('unsat result carries a solution')

    count = brute_force_count(inst) if brute else None
    if count is not None:
        expected = ('unsat', '') if count == 0 else ('sat', ONLY if count == 1 else OTHERS)
        if (d['sat'], d['mul_sol']) != expected:
            problems.append('brute force says %s, solver says %s'
                            % (expected, (d['sat'], d['mul_sol'])))
    return problems, count is not None


def test_instances():
    files = []
    for folder in INSTANCE_DIRS:
        files += glob(os.path.join(ROOT, folder, '**', '*.txt'), recursive=True)
    files = sorted(f for f in files if not f.endswith('-solution.txt'))

    failures, brute_checked, slowest = 0, 0, []
    for path in files:
        name = os.path.relpath(path, ROOT)
        inst = parse_instance(path)
        d = Solver(path, silent=True)
        problems, bruted = check_result(inst, d)
        brute_checked += bruted

        solution_file = path[:-4] + '-solution.txt'
        if os.path.exists(solution_file):
            with open(solution_file) as f:
                given = [line.strip() for line in f if line.strip()]
            if given[0] != d['sat']:
                problems.append('provided solution says %s' % given[0])
            if given[0] == 'sat':
                # The provided assignment must also pass our checker; this
                # guards the parser and the checker themselves.
                bad = violations(inst, read_assignment(given[1:], inst.n_steps))
                if bad:
                    problems.append('provided solution fails checker: %s' % bad)

        base = os.path.basename(path)
        if os.path.dirname(name) == 'instances' and base.startswith('example'):
            number = int(base[len('example'):-4])
            expected_sat = 'sat' if number in TABLE_SAT else 'unsat'
            if d['sat'] != expected_sat:
                problems.append('appendix table says %s' % expected_sat)
            if d['sat'] == 'sat' and (d['mul_sol'] == ONLY) != (number in TABLE_UNIQUE):
                problems.append('appendix table disagrees on uniqueness')

        slowest.append((int(d['exe_time'][:-2]), name))
        if problems:
            failures += 1
            print('FAIL %s: %s' % (name, '; '.join(map(str, problems))))

    print('%d instances solved, %d failed, %d cross-checked by brute force'
          % (len(files), failures, brute_checked))
    print('slowest:')
    for ms, name in sorted(slowest, reverse=True)[:8]:
        print('  %6d ms  %s' % (ms, name))
    return failures


def random_instance(rng):
    n_steps, n_users = rng.randint(2, 6), rng.randint(2, 6)
    steps = ['s%d' % (i + 1) for i in range(n_steps)]
    users = ['u%d' % (i + 1) for i in range(n_users)]
    lines = []
    for u in users:
        if rng.random() < 0.6:
            lines.append(' '.join(['Authorisations', u]
                                  + rng.sample(steps, rng.randint(0, n_steps))))
    for _ in range(rng.randint(0, 3)):
        lines.append('Separation-of-duty ' + ' '.join(rng.sample(steps, 2)))
    for _ in range(rng.randint(0, 2)):
        lines.append('Binding-of-duty ' + ' '.join(rng.sample(steps, 2)))
    for _ in range(rng.randint(0, 2)):
        group = rng.sample(steps, rng.randint(2, n_steps))
        lines.append('At-most-k %d %s' % (rng.randint(1, len(group)), ' '.join(group)))
    for _ in range(rng.randint(0, 2)):
        shuffled = rng.sample(users, rng.randint(1, n_users))
        n_teams = rng.randint(1, len(shuffled))
        teams = [shuffled[i::n_teams] for i in range(n_teams)]
        lines.append('One-team %s %s' % (
            ' '.join(rng.sample(steps, rng.randint(1, n_steps))),
            ' '.join('(%s)' % ' '.join(team) for team in teams)))
    rng.shuffle(lines)
    header = ['#Steps: %d' % n_steps, '#Users: %d' % n_users,
              '#Constraints: %d' % len(lines)]
    return '\r\n'.join(header + lines)


def test_random(n=1500, seed=3070):
    rng = random.Random(seed)
    failures, sat, unique = 0, 0, 0
    default_limit = wsp.MAX_PATTERN_SUBSETS
    fd, path = tempfile.mkstemp(suffix='.txt')
    os.close(fd)
    try:
        for i in range(n):
            text = random_instance(rng)
            with open(path, 'w', newline='') as f:
                f.write(text)
            inst = parse_instance(path)
            # Even runs use the pattern encoding of at-most-k, odd runs the
            # user-indicator fallback.
            wsp.MAX_PATTERN_SUBSETS = default_limit if i % 2 == 0 else 0
            d = Solver(path, silent=True, num_workers=1)
            problems, _ = check_result(inst, d)
            sat += d['sat'] == 'sat'
            unique += d['mul_sol'] == ONLY
            if problems:
                failures += 1
                print('FAIL random #%d: %s\n%s\n' % (i, problems, text))
    finally:
        wsp.MAX_PATTERN_SUBSETS = default_limit
        os.remove(path)
    print('%d random instances vs brute force (%d sat, %d unique), %d failed'
          % (n, sat, unique, failures))
    return failures


if __name__ == '__main__':
    failed = test_random() + test_instances()
    print('ALL CHECKS PASSED' if not failed else '%d CHECKS FAILED' % failed)
    sys.exit(1 if failed else 0)
