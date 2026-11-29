# workflow satisfiability problem solver using ortools cp-sat

from dataclasses import dataclass, field
from pathlib import Path
import re
import time

from ortools.sat.python import cp_model  # pyright: ignore[reportMissingImports]


@dataclass # auto does __init__
class WSPInstance:
    num_steps: int
    num_users: int
    authorisations: dict = field(default_factory=dict)
    binding_of_duty: list = field(default_factory=list)
    separation_of_duty: list = field(default_factory=list)
    at_most_k: list = field(default_factory=list)
    one_team: list = field(default_factory=list)


def parse_id(token):
    # convert the input identifiers from 1-based to 0-based
    return int(token[1:]) - 1


def parse_instance(filename):
    lines = Path(filename).read_text(encoding="utf-8-sig").splitlines()
    headers = {}
    constraints = []

    for line in lines:
        line = line.strip()
        if not line:
            continue

        if line.startswith("#"):
            match = re.match(r"#\s*(Steps|Users|Constraints)\s*:\s*(\d+)", line, re.I)
            if match:
                headers[match.group(1).lower()] = int(match.group(2))
        else:
            constraints.append(line)

    if len(constraints) != headers["constraints"]:
        raise ValueError("The declared constraint count does not match the file")
    
    instance = WSPInstance(headers["steps"], headers["users"])

    # keep parenthesised teams together when splitting the line
    for line in constraints:
        tokens = re.findall(r"\([^)]*\)|\S+", line)
        kind = tokens[0].lower()
        args = tokens[1:]

        if kind == "authorisations":
            user = parse_id(args[0])
            instance.authorisations[user] = tuple(parse_id(s) for s in args[1:])

        elif kind == "binding-of-duty":
            instance.binding_of_duty.append(
                (parse_id(args[0]), parse_id(args[1]))
            )

        elif kind == "separation-of-duty":
            instance.separation_of_duty.append(
                (parse_id(args[0]), parse_id(args[1]))
            )

        elif kind == "at-most-k":
            k = int(args[0])
            steps = tuple(parse_id(s) for s in args[1:])
            instance.at_most_k.append((k, steps))

        elif kind == "one-team":
            steps = []
            teams = []
            for token in args:
                if token.startswith("("):
                    members = token[1:-1].split()
                    teams.append(tuple(parse_id(u) for u in members))
                else:
                    steps.append(parse_id(token))
            instance.one_team.append((tuple(steps), tuple(teams)))

    return instance


def build_model(instance):
    model = cp_model.CpModel()
    n = instance.num_steps
    m = instance.num_users

    # x[step][user] is 1 when that user performs that step
    x = [
        [model.NewBoolVar(f"x_{s}_{u}") for u in range(m)]
        for s in range(n)
    ]

    # each step must have exactly one assigned user
    for s in range(n):
        model.AddExactlyOne(x[s])

    # authorisations
    for user, allowed_steps in instance.authorisations.items():
        for step in range(n):
            if step not in allowed_steps:
                model.Add(x[step][user] == 0)

    # binding of duty: both steps must have the same user
    for first, second in instance.binding_of_duty:
        for user in range(m):
            model.Add(x[first][user] == x[second][user])

    # separation of duty: the same user cannot do both steps
    for first, second in instance.separation_of_duty:
        for user in range(m):
            model.Add(x[first][user] + x[second][user] <= 1)

    # at-most-k: count how many different users perform the listed steps
    for number, (k, steps) in enumerate(instance.at_most_k):
        used = []

        for user in range(m):
            is_used = model.NewBoolVar(f"used_{number}_{user}")

            for step in steps:
                model.Add(x[step][user] <= is_used)

            model.Add(is_used <= sum(x[step][user] for step in steps))
            used.append(is_used)

        model.Add(sum(used) <= k)

    # one-team: all listed steps must be done by members of one selected team
    for number, (steps, teams) in enumerate(instance.one_team):
        chosen = [model.NewBoolVar(f"team_{number}_{i}") for i in range(len(teams))]
        model.AddExactlyOne(chosen)

        user_team = {}
        for team_index, team in enumerate(teams):
            for user in team:
                user_team[user] = team_index

        for step in steps:
            for user in range(m):
                if user not in user_team:
                    model.Add(x[step][user] == 0)
                else:
                    model.Add(x[step][user] <= chosen[user_team[user]])

    return model, x


def Solver(filename, **kwargs):
    start = time.perf_counter()
    time_limit = kwargs.get("time_limit")
    workers = kwargs.get("workers", 1)

    if workers < 1:
      raise ValueError("workers must be at least 1")

    if time_limit is not None:
        time_limit = float(time_limit)
        if time_limit <= 0:
            raise ValueError("time_limit must be positive")
    
    instance = parse_instance(filename)
    model, x = build_model(instance)

    solver = cp_model.CpSolver()
    solver.parameters.log_search_progress = not kwargs.get("silent", True)
    solver.parameters.num_search_workers = workers

    if time_limit is not None:
        remaining = time_limit - (time.perf_counter() - start)
        if remaining <= 0:
            status = cp_model.UNKNOWN
        else:
            solver.parameters.max_time_in_seconds = remaining
            status = solver.Solve(model)
    else:
        status = solver.Solve(model)

    elapsed = f"{(time.perf_counter() - start) * 1000:.2f}ms"

    if status == cp_model.INFEASIBLE:
        return {
            "sat": "unsat",
            "sol": [],
            "mul_sol": "no solution exists",
            "exe_time": elapsed
        }

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {
            "sat": "unknown",
            "sol": [],
            "mul_sol": "uniqueness could not be determined",
            "exe_time": elapsed
        }

    # read the user assigned to each step
    assignment = []
    solution = []
    for step in range(instance.num_steps):
        for user in range(instance.num_users):
            if solver.Value(x[step][user]):
                assignment.append(user)
                solution.append(f"s{step + 1}: u{user + 1}")
                break

    # exclude this assignment to check whether another one exists
    model.Add(
        sum(x[step][assignment[step]] for step in range(instance.num_steps))
        <= instance.num_steps - 1
    )

    second_solver = cp_model.CpSolver()
    second_solver.parameters.log_search_progress = not kwargs.get("silent", True)
    second_solver.parameters.num_search_workers = workers

    if time_limit is not None:
        remaining = time_limit - (time.perf_counter() - start)
        if remaining <= 0:
            second_status = cp_model.UNKNOWN
        else:
            second_solver.parameters.max_time_in_seconds = remaining
            second_status = second_solver.Solve(model)
    else:
        second_status = second_solver.Solve(model)

    if second_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        multiple = "other solutions exist"
    elif second_status == cp_model.INFEASIBLE:
        multiple = "this is the only solution"
    else:
        multiple = "uniqueness could not be determined"

    return {
        "sat": "sat",
        "sol": solution,
        "mul_sol": multiple,
        "exe_time": f"{(time.perf_counter() - start) * 1000:.2f}ms"
    }


if __name__ == "__main__":
    import argparse
    from helper import transform_output

    parser = argparse.ArgumentParser(description="Solve a WSP instance")
    parser.add_argument("instance")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--time-limit", type=float, default=None)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()

    result = Solver(
        args.instance,
        silent=not args.verbose,
        time_limit=args.time_limit,
        workers=args.workers
    )
    
    print(transform_output(result))
