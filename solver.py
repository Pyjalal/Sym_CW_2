# -*- coding: utf-8 -*-
"""COMP3070 Coursework 2: Workflow Satisfiability Problem (WSP) solver.

The solver reads a WSP instance, encodes it as a CP-SAT model (OR-Tools) and
reports whether it is satisfiable, one satisfying assignment of users to
steps, and whether that assignment is the only one.

Encoding in brief
-----------------
* x[s][u] is a Boolean meaning "step s is assigned user u". It is created only
  for users that may take the step, so authorisations cost nothing at solve
  time. Exactly one x[s][u] is true for each step.
* Binding-of-duty is handled before the model is built: bound steps are merged
  into one class (union-find) that shares a single row of variables.
* Separation-of-duty forbids the two steps from sharing any user.
* At-most-k uses the fact that "at most k users cover T" is the same as "every
  k+1 steps of T contain two steps done by the same user". A Boolean
  same[a][b] (which forces steps a and b onto one user) is shared between all
  at-most-k constraints. When the number of (k+1)-subsets is too large, a
  per-user indicator encoding is used instead.
* One-team uses one Boolean per team; a user of a team may only be picked for
  the steps of the constraint when that team is the selected one.

Uniqueness is decided by forbidding the solution that was found and solving
once more.
"""

import re
from itertools import combinations
from math import comb
from time import time as currenttime

from ortools.sat.python import cp_model

# Above this many (k+1)-subsets, at-most-k falls back to user indicators.
MAX_PATTERN_SUBSETS = 5000

# CP-SAT parameters applied to every solve. The model is purely Boolean, so
# the linear relaxation is switched off, and one presolve pass is enough:
# further passes cost more time than they save (see results/tuning).
SOLVER_PARAMS = {'linearization_level': 0, 'max_presolve_iterations': 1}

STEP_RE = re.compile(r'\bs(\d+)\b')
USER_RE = re.compile(r'\bu(\d+)\b')
TEAM_RE = re.compile(r'\(([^)]*)\)')
NUMBER_RE = re.compile(r'\d+')


class Instance:
    """A parsed WSP instance. Steps and users are 0-based internally."""

    def __init__(self):
        self.n_steps = 0
        self.n_users = 0
        self.auth = {}        # user -> set of steps the user is authorised for
        self.sod = []         # (step, step)
        self.bod = []         # (step, step)
        self.at_most_k = []   # (k, [steps])
        self.one_team = []    # ([steps], [[users of team 1], [users of team 2], ...])


def parse_instance(filename):
    """Read an instance file. Keywords are case-insensitive and extra
    whitespace is ignored."""
    inst = Instance()
    with open(filename, encoding='utf-8-sig') as f:
        for raw in f:
            line = raw.strip().lower()
            if not line:
                continue
            if line.startswith('#'):
                value = int(NUMBER_RE.search(line).group())
                if line.startswith('#steps'):
                    inst.n_steps = value
                elif line.startswith('#users'):
                    inst.n_users = value
                continue

            steps = [int(s) - 1 for s in STEP_RE.findall(line)]
            if line.startswith('authorisations'):
                user = int(USER_RE.search(line).group(1)) - 1
                allowed = set(steps)
                # A user's authorisations are given at most once; if they are
                # repeated anyway, every list has to hold.
                inst.auth[user] = inst.auth[user] & allowed if user in inst.auth else allowed
            elif line.startswith('separation-of-duty'):
                inst.sod.append((steps[0], steps[1]))
            elif line.startswith('binding-of-duty'):
                inst.bod.append((steps[0], steps[1]))
            elif line.startswith('at-most-k'):
                k = int(line.split()[1])
                inst.at_most_k.append((k, steps))
            elif line.startswith('one-team'):
                head = line.split('(', 1)[0]
                team_steps = [int(s) - 1 for s in STEP_RE.findall(head)]
                teams = [[int(u) - 1 for u in USER_RE.findall(team)]
                         for team in TEAM_RE.findall(line)]
                inst.one_team.append((team_steps, teams))
            else:
                raise ValueError('Unknown constraint: ' + raw.strip())
    return inst


def build_model(inst):
    """Encode the instance as a CP-SAT model.

    Returns (model, x, rep), where rep[s] is the representative step of the
    binding-of-duty class of s and x[rep[s]] maps each candidate user to its
    Boolean variable. Returns None when preprocessing alone proves that the
    instance is unsatisfiable.
    """
    n_steps, n_users = inst.n_steps, inst.n_users

    # Binding-of-duty: merge bound steps into classes with union-find.
    parent = list(range(n_steps))

    def find(s):
        while parent[s] != s:
            parent[s] = parent[parent[s]]
            s = parent[s]
        return s

    for a, b in inst.bod:
        parent[find(a)] = find(b)
    rep = [find(s) for s in range(n_steps)]
    reps = sorted(set(rep))

    def classes_of(steps):
        """The distinct classes a list of steps falls into, in a fixed order."""
        return sorted({rep[s] for s in steps})

    # Authorisations: a user is a candidate for a class only if the user may
    # take every step of that class. Users without a list may take anything.
    allowed = {r: set(range(n_users)) for r in reps}
    for user, steps in inst.auth.items():
        for s in range(n_steps):
            if s not in steps:
                allowed[rep[s]].discard(user)

    # One-team: users outside every team can never take the steps involved.
    for steps, teams in inst.one_team:
        members = {u for team in teams for u in team}
        for r in classes_of(steps):
            allowed[r] &= members

    if any(not allowed[r] for r in reps):
        return None

    # Separation-of-duty inside one binding-of-duty class is a contradiction.
    sod_pairs = set()
    for a, b in inst.sod:
        ra, rb = rep[a], rep[b]
        if ra == rb:
            return None
        sod_pairs.add((min(ra, rb), max(ra, rb)))

    model = cp_model.CpModel()
    x = {r: {u: model.NewBoolVar('x_%d_%d' % (r, u)) for u in sorted(allowed[r])}
         for r in reps}
    for r in reps:
        model.AddExactlyOne(x[r].values())

    for a, b in sorted(sod_pairs):
        for u in x[a].keys() & x[b].keys():
            model.AddBoolOr([x[a][u].Not(), x[b][u].Not()])

    # same[a, b] is true only if classes a and b are assigned the same user.
    # The implication is one-directional on purpose: the solver may always set
    # it to true when the two classes do share a user, which is all the
    # at-most-k encoding below relies on.
    same = {}

    def same_user(a, b):
        key = (min(a, b), max(a, b))
        if key not in same:
            var = model.NewBoolVar('same_%d_%d' % key)
            for p, q in (key, key[::-1]):
                for u, xp in x[p].items():
                    if u in x[q]:
                        model.AddBoolOr([var.Not(), xp.Not(), x[q][u]])
                    else:
                        model.AddBoolOr([var.Not(), xp.Not()])
            same[key] = var
        return same[key]

    for k, steps in inst.at_most_k:
        group = classes_of(steps)
        if len(group) <= k:
            continue  # cannot be violated
        if comb(len(group), k + 1) <= MAX_PATTERN_SUBSETS:
            # Any k+1 classes must contain two that share a user. Pairs under
            # separation-of-duty can never do so and are left out.
            for subset in combinations(group, k + 1):
                literals = [same_user(a, b) for a, b in combinations(subset, 2)
                            if (a, b) not in sod_pairs]
                if not literals:
                    return None
                model.AddBoolOr(literals)
        else:
            # used[u] is forced to true whenever u takes a step of the group.
            used = {}
            for r in group:
                for u, var in x[r].items():
                    if u not in used:
                        used[u] = model.NewBoolVar('')
                    model.AddImplication(var, used[u])
            model.Add(sum(used.values()) <= k)

    for steps, teams in inst.one_team:
        group = classes_of(steps)
        if len(teams) == 1:
            continue  # already enforced by restricting the candidates
        team_of = {u: i for i, team in enumerate(teams) for u in team}
        chosen = [model.NewBoolVar('') for _ in teams]
        model.AddExactlyOne(chosen)
        for r in group:
            for u, var in x[r].items():
                model.AddImplication(var, chosen[team_of[u]])

    return model, x, rep


def Solver(filename, **kwargs):
    '''

    :param filename:
    The constraint path

    :param kwargs:

    silent: if True, nothing is printed (default False).
    num_workers: number of search threads for CP-SAT (default: all cores).
    solver_params: dict of CP-SAT parameters that override SOLVER_PARAMS.

    :return:

    A dict with keys:
        sat      - 'sat' or 'unsat'
        sol      - list of strings such as 's1: u3', one per step ('' if unsat)
        mul_sol  - 'other solutions exist' or 'this is the only solution'
                   ('' if unsat)
        exe_time - total time for parsing, modelling and solving, e.g. '12ms'
    '''
    if not kwargs.get('silent', False):
        print(filename)

    starttime = int(currenttime() * 1000)
    d = dict(sat='unsat', sol='', mul_sol='', exe_time='')

    inst = parse_instance(filename)
    built = build_model(inst)
    if built is not None:
        model, x, rep = built

        def solve():
            solver = cp_model.CpSolver()
            params = dict(SOLVER_PARAMS, **kwargs.get('solver_params', {}))
            if kwargs.get('num_workers'):
                params['num_search_workers'] = kwargs['num_workers']
            for name, value in params.items():
                setattr(solver.parameters, name, value)
            status = solver.Solve(model)
            return solver, status

        solver, status = solve()
        if status == cp_model.OPTIMAL or status == cp_model.FEASIBLE:
            d['sat'] = 'sat'
            assigned = {r: next(u for u, var in row.items() if solver.Value(var))
                        for r, row in x.items()}
            d['sol'] = ['s%i: u%i' % (s + 1, assigned[rep[s]] + 1)
                        for s in range(inst.n_steps)]

            # Is there a second solution? Forbid this one and solve again.
            # Steps of one binding-of-duty class always move together, so
            # blocking the assignment of the classes blocks exactly this
            # solution and nothing else.
            model.AddBoolOr([x[r][u].Not() for r, u in assigned.items()])
            solver, status = solve()
            if status == cp_model.OPTIMAL or status == cp_model.FEASIBLE:
                d['mul_sol'] = 'other solutions exist'
            else:
                d['mul_sol'] = 'this is the only solution'

    endtime = int(currenttime() * 1000)
    d['exe_time'] = str(endtime - starttime) + 'ms'
    return d


if __name__ == '__main__':
    import sys

    from helper import transform_output

    dpath = sys.argv[1] if len(sys.argv) > 1 else 'instances/example3.txt'
    d = Solver(dpath, silent=False)
    s = transform_output(d)
    print(s)
