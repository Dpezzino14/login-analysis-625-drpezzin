COURSE = "625"
NETID = "drpezzin"

# SOC 2 login-log audit bot.
# Run `python bot.py` to rebuild FACTS.md, the CSVs and the charts from scratch.
# Run `python bot.py --check` to run the pipeline twice and confirm every output
# file is byte-for-byte identical.

import argparse
import hashlib
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (must follow matplotlib.use)
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parent
LOG_PATH = ROOT / "data" / "login_log.csv.gz"
EMP_PATH = ROOT / "data" / "employee_data.csv"
FACTS_PATH = ROOT / "FACTS.md"
CHARTS_DIR = ROOT / "charts"
CSV_DIR = ROOT  # CSV outputs live in the repo root

PART_TITLES = {
    2: "Part 2: Basic questions",
    3: "Part 3: Employee analysis",
    4: "Part 4: Data integrity",
    5: "Part 5: Holidays",
    6: "Part 6: Travel distance",
    7: "Part 7: Find something on your own",
}


# ---------------------------------------------------------------- helpers


def write_csv(df, name):
    """Write a CSV to the repo root in a fixed, reproducible format."""
    path = CSV_DIR / name
    df.to_csv(path, index=False, lineterminator="\n", float_format="%.6f")
    return path


def save_chart(fig, name):
    """Save a figure to charts/ as PNG without version metadata, so reruns match."""
    CHARTS_DIR.mkdir(exist_ok=True)
    path = CHARTS_DIR / name
    fig.savefig(path, format="png", dpi=100, metadata={"Software": None})
    plt.close(fig)
    return path


def md_table(df):
    """Render a DataFrame as a markdown table (no index)."""
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join(str(v) for v in row) + " |")
    return lines


# ---------------------------------------------------------------- loading


def load_data():
    """Load the login log and employee file with explicit types and date formats.

    Only empty cells become null. The log is kept in file order.
    """
    log = pd.read_csv(
        LOG_PATH,
        dtype=str,
        keep_default_na=False,
        na_values=[""],
    )
    log["LogEntry"] = log["LogEntry"].astype("int64")
    log["Latitude"] = log["Latitude"].astype("float64")
    log["Longitude"] = log["Longitude"].astype("float64")
    log["LoginDateTime"] = pd.to_datetime(
        log["Date"] + " " + log["LoginTime"], format="%Y-%m-%d %H:%M:%S"
    )
    log["Date"] = pd.to_datetime(log["Date"], format="%Y-%m-%d")

    emp = pd.read_csv(
        EMP_PATH,
        dtype=str,
        keep_default_na=False,
        na_values=[""],
    )
    # Blank dates stay null (NaT); any other unparseable value raises an error.
    emp["StartDate"] = pd.to_datetime(emp["StartDate"], format="%m/%d/%Y")
    emp["EndDate"] = pd.to_datetime(emp["EndDate"], format="%m/%d/%Y")
    return log, emp


# ---------------------------------------------------------------- sanity checks


def sanity_checks(log, emp):
    """Print and return basic counts and data-quality findings. Nothing is dropped."""
    results = {}

    results["rows"] = {"login_log": len(log), "employee_data": len(emp)}

    results["nulls_log"] = log.isna().sum()
    results["nulls_emp"] = emp.isna().sum()

    outcomes = log["LoginSuccess"].value_counts()
    unexpected = sorted(set(outcomes.index) - {"Success", "Failure"})
    if unexpected:
        raise ValueError(f"Unexpected LoginSuccess values: {unexpected}")
    successes = int(outcomes.get("Success", 0))
    failures = int(outcomes.get("Failure", 0))
    total = len(log)
    if successes + failures != total:
        raise ValueError(
            f"Successes ({successes}) + failures ({failures}) != total ({total})"
        )
    results["outcomes"] = {"Success": successes, "Failure": failures, "Total": total}

    results["missing_start"] = (
        emp.loc[emp["StartDate"].isna(), ["UserName", "FirstName", "LastName"]]
        .sort_values("UserName", kind="mergesort")
        .reset_index(drop=True)
    )

    bad = emp.loc[emp["EndDate"] < emp["StartDate"]].copy()
    bad["StartDate"] = bad["StartDate"].dt.strftime("%Y-%m-%d")
    bad["EndDate"] = bad["EndDate"].dt.strftime("%Y-%m-%d")
    results["end_before_start"] = (
        bad[["UserName", "FirstName", "LastName", "StartDate", "EndDate"]]
        .sort_values("UserName", kind="mergesort")
        .reset_index(drop=True)
    )

    not_in_emp = log.loc[~log["UserName"].isin(emp["UserName"]), "UserName"]
    results["log_users_not_in_emp"] = (
        not_in_emp.value_counts()
        .rename_axis("UserName")
        .reset_index(name="LogRows")
        .sort_values("UserName", kind="mergesort")
        .reset_index(drop=True)
    )

    # Console report
    print("== Sanity checks")
    for name, n in results["rows"].items():
        print(f"Rows in {name}: {n:,}")
    print("Nulls per column, login_log:")
    print(results["nulls_log"].to_string())
    print("Nulls per column, employee_data:")
    print(results["nulls_emp"].to_string())
    print(
        f"Successes {successes:,} + failures {failures:,} = {total:,} total attempts: OK"
    )
    print(f"Employees missing StartDate: {len(results['missing_start'])}")
    print(results["missing_start"].to_string(index=False))
    print(f"Employees with EndDate before StartDate: {len(results['end_before_start'])}")
    print(results["end_before_start"].to_string(index=False))
    print(
        "Log usernames not in employee file: "
        f"{len(results['log_users_not_in_emp'])}"
    )
    print(results["log_users_not_in_emp"].to_string(index=False))

    return results


def data_checks_section(results):
    """Markdown lines for the 'Data checks' section of FACTS.md."""
    r = results
    o = r["outcomes"]
    lines = [
        f"- Rows in login_log.csv.gz: {r['rows']['login_log']:,}",
        f"- Rows in employee_data.csv: {r['rows']['employee_data']:,}",
        f"- Successes {o['Success']:,} + failures {o['Failure']:,} "
        f"= {o['Total']:,} total attempts (check passed)",
        "",
        "Null (blank) values per column, login_log:",
        "",
    ]
    lines += md_table(
        r["nulls_log"].rename_axis("Column").reset_index(name="Nulls")
    )
    lines += ["", "Null (blank) values per column, employee_data:", ""]
    lines += md_table(
        r["nulls_emp"].rename_axis("Column").reset_index(name="Nulls")
    )
    lines += [
        "",
        "Data-quality findings (reported, not dropped):",
        "",
        f"Employees with no StartDate: {len(r['missing_start'])}",
        "",
    ]
    lines += md_table(r["missing_start"])
    lines += [
        "",
        f"Employees whose EndDate is before their StartDate: "
        f"{len(r['end_before_start'])}",
        "",
    ]
    lines += md_table(r["end_before_start"])
    lines += [
        "",
        f"Log usernames with no row in the employee file: "
        f"{len(r['log_users_not_in_emp'])}",
        "",
    ]
    lines += md_table(r["log_users_not_in_emp"])
    return lines


# ---------------------------------------------------------------- parts


def part2(log, emp):
    return ["_Not yet built._"]


def part3(log, emp):
    return ["_Not yet built._"]


def part4(log, emp):
    return ["_Not yet built._"]


def part5(log, emp):
    return ["_Not yet built._"]


def part6(log, emp):
    return ["_Not yet built._"]


def part7(log, emp):
    return ["_Not yet built._"]


# ---------------------------------------------------------------- FACTS.md


def write_facts(data_checks, sections):
    """Rewrite FACTS.md from scratch (mode 'w', never append)."""
    lines = [
        f"# FACTS — login analysis {COURSE} ({NETID})",
        "",
        "_Generated by bot.py. Do not edit by hand; rerun bot.py instead._",
        "",
        "## Data checks",
        "",
    ]
    lines += data_checks
    for part in sorted(PART_TITLES):
        lines += ["", f"## {PART_TITLES[part]}", ""]
        lines += sections[part]
    text = "\n".join(lines) + "\n"
    with open(FACTS_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


# ---------------------------------------------------------------- main


def main():
    log, emp = load_data()
    results = sanity_checks(log, emp)
    sections = {
        2: part2(log, emp),
        3: part3(log, emp),
        4: part4(log, emp),
        5: part5(log, emp),
        6: part6(log, emp),
        7: part7(log, emp),
    }
    write_facts(data_checks_section(results), sections)
    print(f"Wrote {FACTS_PATH.name}")


def output_hashes():
    """SHA-256 of FACTS.md, every CSV in the repo root, and every chart PNG."""
    files = [FACTS_PATH]
    files += sorted(CSV_DIR.glob("*.csv"))
    if CHARTS_DIR.exists():
        files += sorted(CHARTS_DIR.glob("*.png"))
    return {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in files
        if p.exists()
    }


def check():
    """Run the pipeline twice in place and confirm all outputs are identical."""
    main()
    first = output_hashes()
    main()
    second = output_hashes()

    print("== Reproducibility check")
    ok = True
    for name in sorted(set(first) | set(second)):
        same = first.get(name) == second.get(name)
        ok = ok and same
        print(f"{'identical' if same else 'DIFFERENT'}: {name}")
    print("PASS: all outputs identical" if ok else "FAIL: outputs differ")
    return ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SOC 2 login-log audit bot")
    parser.add_argument(
        "--check",
        action="store_true",
        help="run the pipeline twice and confirm every output is identical",
    )
    args = parser.parse_args()
    if args.check:
        sys.exit(0 if check() else 1)
    main()
