# run the solver over every .txt instance in a folder and export CSV results

# example:
# python benchmark.py ./instances --output benchmark_results.csv --workers 8

import argparse
import csv
from pathlib import Path

from wsp import Solver


def main():

    parser = argparse.ArgumentParser(description="Benchmark WSP instances in a folder.")
    parser.add_argument("folder", help="Folder containing .txt instance files (searched recursively)")
    parser.add_argument("--output", default="benchmark_results.csv", help="Output CSV filename")
    parser.add_argument("--time-limit", type=float, default=None, help="Overall seconds per instance")
    parser.add_argument("--workers", type=int, default=1, help="CP-SAT workers per instance")
    args = parser.parse_args()

    root = Path(args.folder)
    if not root.is_dir():
        parser.error(f"Not a directory: {root}")

    instance_files = sorted(root.rglob("*.txt"))
    if not instance_files:
        parser.error(f"No .txt files found under {root}")

    rows = []
    for index, filename in enumerate(instance_files, start=1):
        print(f"[{index}/{len(instance_files)}] {filename}")
        try:
            print(f"Running {filename}...", flush=True)
            result = Solver(
                filename,
                silent=False,
                time_limit=args.time_limit,
                workers=args.workers    
            )
            rows.append({
                "instance": str(filename),
                "sat": result["sat"],
                "uniqueness": result["mul_sol"],
                "execution_time": result["exe_time"],
                "error": "",
            })
        except Exception as exc:  # keep the batch running if one file is malformed
            rows.append({
                "instance": str(filename),
                "sat": "error",
                "uniqueness": "not checked",
                "execution_time": "",
                "error": str(exc),
            })

    output_path = Path(args.output)
    fieldnames = [
        "instance",
        "sat",
        "uniqueness",
        "execution_time",
        "error"
    ]
    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} result(s) to {output_path.resolve()}")


if __name__ == "__main__":
    main()
