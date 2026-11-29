Workflow Satisfiability Problem (WSP) - Coursework 2

This project implements the coursework's five constraint types using Python and Google OR-Tools CP-SAT.

1 - Installation

python -m pip install -r requirements.txt

2 - Run one instance

python wsp.py example.txt

3 - Verbose CP-SAT search logging:

python wsp.py example.txt --verbose

4 - Set an overall time limit, including the uniqueness check, and/or use a parallel workers value:

python wsp.py example3.txt --time-limit 30 --workers 8

5 - Benchmark a folder of unseen instances

Place the folders under a common directory, then run:

python benchmark.py ./instances --output benchmark_results.csv --workers 8

- Script searches recursively for `.txt` files and records the result for each instance
- A time limit can be specified with `--time-limit 30`

6 - Input conventions

- Header lines: `#Steps: N`, `#Users: N`, `#Constraints: N`
- Step and user identifiers are 1-based in files (`s1`, `u1`)
- Constraint names are case-insensitive
- One-team members are grouped in parentheses: `(u1 u2) (u4 u5)`
- A user with no authorisation line is unrestricted; meanwhile a user with an empty authorisation line cannot perform any step
