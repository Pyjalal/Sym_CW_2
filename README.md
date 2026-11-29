# COMP3070 Coursework 2: Workflow Satisfiability Problem

A CP-SAT (Google OR-Tools) solver for the Workflow Satisfiability Problem
described in `docs/COMP3070_Coursework2_Appendx 1 (2026-27).pdf`. Given users,
steps and constraints (authorisations, separation-of-duty, binding-of-duty,
at-most-k, one-team) it reports whether an assignment of users to steps exists,
gives one, and says whether it is the only one.

## Setup

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## Usage

```
.venv\Scripts\python solver.py instances/example3.txt
```

```
sat
s1: u3
s2: u1
s3: u3
this is the only solution
20ms
```

From Python, as in the coursework template:

```python
from solver import Solver
from helper import transform_output

d = Solver('instances/example3.txt', silent=True)
print(transform_output(d))
```

`Solver` returns a dict with `sat` (`'sat'`/`'unsat'`), `sol` (a list such as
`['s1: u3', ...]`), `mul_sol` (`'other solutions exist'` or
`'this is the only solution'`) and `exe_time`, which covers parsing, model
building and both solves.

## Files

| File | Purpose |
|---|---|
| `solver.py` | Parser, CP-SAT model and the `Solver` entry point |
| `helper.py` | `transform_output`, as provided |
| `test_solver.py` | Correctness checks (see below) |
| `benchmark.py` | Timing runs; writes `results/benchmark*.csv` and `.md` |
| `instances/`, `additional-examples/` | Provided instances and reference solutions |
| `results/` | Benchmark output |

## How the model works

* **Variables.** `x[s][u]` is true when step `s` is assigned user `u`. A
  variable exists only for users allowed to take the step, so authorisations
  are handled by simply not creating variables. Each step has exactly one true
  variable.
* **Binding-of-duty** is resolved before modelling: bound steps are merged
  (union-find) and share one row of variables, whose candidates are the users
  authorised for every step in the class.
* **Separation-of-duty** adds, for each user both steps could take, a clause
  forbidding that user on both.
* **At-most-k** over steps `T` is equivalent to "any `k+1` steps of `T` include
  two steps done by the same user". A Boolean `same[a][b]` forces steps `a` and
  `b` onto one user, and each `(k+1)`-subset gets one clause over its `same`
  variables. This needs no per-user counting, which matters with 500+ users.
  If there would be more than 5000 subsets, a per-user indicator encoding is
  used instead.
* **One-team** has one Boolean per team (exactly one true). Users outside every
  team are removed from the candidates; picking a user implies their team.
* **Uniqueness.** After a solution is found, a clause forbidding it is added
  and the model is solved again.

## Checks

```
.venv\Scripts\python test_solver.py
```

* 1500 random small instances are compared with brute-force enumeration, for
  satisfiability and for uniqueness, alternating between the two at-most-k
  encodings.
* All 259 provided instances are solved. Each returned assignment is verified
  by an independent checker written directly from the constraint definitions;
  the sat/unsat verdict is compared with the provided `*-solution.txt` and
  with the Sat/Unique table in the appendix; small instances are also
  brute-forced.

## Benchmarks

```
.venv\Scripts\python benchmark.py
```

Results on a 16-thread Windows laptop, median of three runs per instance
(full table in `results/benchmark.md`, per instance in `results/benchmark.csv`):

| Group | Instances | Mean | Max |
|---|---:|---:|---:|
| Examples 1-8 (small) | 8 | 10 ms | 31 ms |
| Examples 9-15 (medium) | 7 | 91 ms | 283 ms |
| Examples 16-19 (large) | 4 | 3.8 s | 7.7 s |
| 3-, 4-, 5-constraint (10 steps, 50 users) | 60 | 27 ms | 80 ms |
| 4-constraint-hard (60 steps, 500 users) | 20 | 6.5 s | 14.5 s |

`results/tuning/` holds the three parameter settings tried on the hard set.

## Comparison with another implementation

`compare.py` runs a second `Solver` on the same instances, times both the same
way and verifies every answer. Results against Mashhood's `wsp.py` (branch
`mashhood`) are in `results/compare-*.md`:

* 215 small and medium instances: identical verdicts on satisfiability and
  uniqueness; all assignments valid.
* 10 large instances, `wsp.py` given 16 workers and 60 s each: it finished one
  (example18, 24.9 s) and timed out on nine. This solver took 1.5-10.6 s on
  each.
