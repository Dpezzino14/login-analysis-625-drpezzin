COURSE = "625"
NETID = "drpezzin"

# SOC 2 login-log audit bot.
# Run `python bot.py` to rebuild FACTS.md, the CSVs and the charts from scratch.
# Run `python bot.py --check` to run the pipeline twice and confirm every output
# file is byte-for-byte identical.

import argparse
import hashlib
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (must follow matplotlib.use)
import matplotlib.ticker  # noqa: E402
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


def write_csv(df, name, float_format="%.6f"):
    """Write a CSV to the repo root in a fixed, reproducible format."""
    path = CSV_DIR / name
    df.to_csv(path, index=False, lineterminator="\n", float_format=float_format)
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


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Chart styling (single series, light surface)
SERIES_COLOR = "#257de0"
TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
GRID_COLOR = "#e7e7e7"
AXIS_COLOR = "#c2c2c2"


def weekday_bar_chart(counts, name, title):
    """Bar chart of a Monday-to-Sunday series of counts, saved to charts/."""
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.bar(counts.index, counts.values, width=0.7, color=SERIES_COLOR, zorder=2)
    ax.set_title(title, loc="left", color=TEXT_PRIMARY, fontsize=12)
    ax.set_ylabel("Login attempts", color=TEXT_SECONDARY)
    ax.yaxis.set_major_formatter(
        matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}")
    )
    ax.grid(axis="y", color=GRID_COLOR, linewidth=0.8, zorder=0)
    ax.tick_params(colors=TEXT_SECONDARY, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS_COLOR)
    fig.tight_layout()
    return save_chart(fig, name)


def part2_basics(log, emp):
    """Part 2: total attempts, failure rate, attempts by weekday, attempts per
    employee per active day."""
    lines = []

    # a. Total login attempts
    total = len(log)
    lines += [f"**a. Total login attempts:** {total:,}", ""]

    # b. Percentage of all logins that failed
    failures = int((log["LoginSuccess"] == "Failure").sum())
    pct_failed = round(failures / total * 100, 2)
    lines += [
        f"**b. Percentage of logins that failed:** {pct_failed:.2f}% "
        f"({failures:,} of {total:,})",
        "",
    ]

    # c. Attempts by day of week, Monday to Sunday
    by_day = (
        log["Date"].dt.dayofweek.value_counts()
        .reindex(range(7), fill_value=0)
        .sort_index()
    )
    by_day.index = WEEKDAYS
    table = by_day.rename_axis("Day").reset_index(name="Attempts")
    table["Attempts"] = table["Attempts"].map(lambda v: f"{v:,}")
    table.loc[len(table)] = ["**Total**", f"**{int(by_day.sum()):,}**"]
    chart = weekday_bar_chart(
        by_day, "part2_logins_by_weekday.png", "Login attempts by day of week"
    )
    lines += ["**c. Login attempts by day of week:**", ""]
    lines += md_table(table)
    lines += [
        "",
        f"![Login attempts by day of week]({chart.relative_to(ROOT).as_posix()})",
        "",
    ]

    # d. Average attempts per employee per active day (option 2: pooled,
    #    employees only)
    emp_log = log[log["UserName"].isin(emp["UserName"])]
    user_days = emp_log.groupby(["UserName", "Date"]).size()
    emp_attempts = int(user_days.sum())
    n_user_days = len(user_days)
    n_employees = user_days.index.get_level_values("UserName").nunique()
    excluded = sorted(set(log["UserName"]) - set(emp["UserName"]))
    avg = round(emp_attempts / n_user_days, 2)
    lines += [
        "**d. Average login attempts per employee per active day:** "
        f"{avg:.2f}",
        "",
        "Definition: total login attempts by employees divided by the number of "
        "employee-days with at least one attempt (successful or failed). An "
        "employee-day is one username on one date. Only usernames in "
        "employee_data.csv count as employees; "
        f"excluded: {', '.join(excluded) if excluded else 'none'} "
        f"({total - emp_attempts:,} attempts).",
        "",
        f"- Employee attempts: {emp_attempts:,}",
        f"- Active employee-days: {n_user_days:,}",
        f"- Employees with at least one attempt: {n_employees:,}",
    ]
    return lines


def part3_employee_logins(log, emp):
    """Every employee with their successful and failed login counts.

    Employee file on the left, per-username log summary on the right, so all
    employees are kept and non-employee usernames (Admin) drop out. A count is 0
    only where the join shows the employee has no log rows at all.
    """
    summary = (
        log.groupby("UserName")["LoginSuccess"]
        .agg(
            SuccessfulLogins=lambda s: int((s == "Success").sum()),
            FailedLogins=lambda s: int((s == "Failure").sum()),
        )
        .reset_index()
    )
    joined = emp.merge(
        summary, on="UserName", how="left", validate="one_to_one", indicator=True
    )
    no_logins = joined["_merge"] == "left_only"
    for col in ("SuccessfulLogins", "FailedLogins"):
        # No log rows for this employee means they logged in zero times.
        joined.loc[no_logins, col] = 0
        if joined[col].isna().any():
            raise ValueError(f"Unexpected null in {col} after the join")
        joined[col] = joined[col].astype("int64")

    joined["EmployeeName"] = joined["FirstName"] + " " + joined["LastName"]
    result = (
        joined[["UserName", "EmployeeName", "SuccessfulLogins", "FailedLogins"]]
        .sort_values(
            ["SuccessfulLogins", "UserName"], ascending=[False, True], kind="mergesort"
        )
        .reset_index(drop=True)
    )
    if len(result) != len(emp):
        raise ValueError(
            f"employee_logins has {len(result)} rows, expected {len(emp)} employees"
        )
    path = write_csv(result, "employee_logins.csv")

    active = int((~no_logins).sum())
    non_emp = log.loc[~log["UserName"].isin(emp["UserName"])]
    non_emp_fail = int((non_emp["LoginSuccess"] == "Failure").sum())
    non_emp_succ = int((non_emp["LoginSuccess"] == "Success").sum())
    total_fail = int((log["LoginSuccess"] == "Failure").sum())
    total_succ = int((log["LoginSuccess"] == "Success").sum())
    checks = pd.DataFrame(
        [
            ["Rows in employee_logins.csv", f"{len(result):,}", f"{len(emp):,} employees"],
            ["Employees with at least one login", f"{active:,}", ""],
            ["Employees with no logins (both counts 0)", f"{int(no_logins.sum()):,}", ""],
            [
                "Sum of SuccessfulLogins",
                f"{int(result['SuccessfulLogins'].sum()):,}",
                f"{total_succ:,} successes in log − {non_emp_succ:,} by non-employees",
            ],
            [
                "Sum of FailedLogins",
                f"{int(result['FailedLogins'].sum()):,}",
                f"{total_fail:,} failures in log − {non_emp_fail:,} by non-employees",
            ],
        ],
        columns=["Check", "Value", "Expected from"],
    )
    lines = [
        "### Employee login counts",
        "",
        f"Saved as `{path.name}`: one row per employee, sorted by SuccessfulLogins "
        "(highest first), then UserName. Employees with no log rows show 0 for "
        "both counts. Usernames not in the employee file are not included.",
        "",
        f"**Row count: {len(result):,}**",
        "",
    ]
    lines += md_table(checks)
    return lines


CONTEXT_COLOR = "#c2c2c2"


def failure_rate_scatter(rates, top, overall, name):
    """Scatter of failure rate vs. total attempts for every username, with the
    top of the list highlighted and the two most extreme points labeled."""
    rest = rates[~rates["UserName"].isin(top["UserName"])]
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(
        rest["TotalAttempts"], rest["FailureRate"] * 100,
        s=22, color=CONTEXT_COLOR, edgecolors="white", linewidths=0.6,
        zorder=2, label="Other usernames",
    )
    ax.scatter(
        top["TotalAttempts"], top["FailureRate"] * 100,
        s=40, color=SERIES_COLOR, edgecolors="white", linewidths=0.8,
        zorder=3, label=f"Top {len(top)} by failure rate",
    )
    ax.axhline(overall * 100, color=TEXT_SECONDARY, linestyle="--", linewidth=1, zorder=1)
    ax.annotate(
        f"Overall {overall * 100:.2f}%",
        xy=(rates["TotalAttempts"].max(), overall * 100),
        xytext=(0, 4), textcoords="offset points",
        ha="right", va="bottom", color=TEXT_SECONDARY, fontsize=9, zorder=4,
        bbox=dict(boxstyle="square,pad=0.2", facecolor="white", edgecolor="none"),
    )
    x_mid = rates["TotalAttempts"].max() / 2
    for row in top.head(2).itertuples(index=False):
        label = row.UserName if row.IsEmployee == "Yes" else f"{row.UserName} (not an employee)"
        right_half = row.TotalAttempts > x_mid  # keep labels inside the plot
        ax.annotate(
            f"{label}\n{row.TotalAttempts:,} attempts, {row.FailureRate * 100:.2f}% failed",
            xy=(row.TotalAttempts, row.FailureRate * 100),
            xytext=(-8 if right_half else 8, -4), textcoords="offset points",
            ha="right" if right_half else "left", va="top",
            color=TEXT_PRIMARY, fontsize=9,
        )
    ax.set_title(
        "Failure rate vs. login attempts, every username in the log",
        loc="left", color=TEXT_PRIMARY, fontsize=12,
    )
    ax.set_xlabel("Total login attempts", color=TEXT_SECONDARY)
    ax.set_ylabel("Failure rate", color=TEXT_SECONDARY)
    ax.set_ylim(0, 108)
    ax.set_xlim(0, rates["TotalAttempts"].max() * 1.05)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(color=GRID_COLOR, linewidth=0.8, zorder=0)
    ax.tick_params(colors=TEXT_SECONDARY, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS_COLOR)
    ax.legend(loc="center right", frameon=False, labelcolor=TEXT_SECONDARY, fontsize=9)
    fig.tight_layout()
    return save_chart(fig, name)


def part3_failure_rates(log, emp, top_n=15):
    """Failure rate for every username in the log, employee or not; top N.

    Log summary on the left, employee file on the right, so every username in
    the log is kept. IsEmployee comes from the join's match indicator.
    """
    summary = (
        log.groupby("UserName")["LoginSuccess"]
        .agg(
            TotalAttempts="size",
            Failures=lambda s: int((s == "Failure").sum()),
        )
        .reset_index()
    )
    joined = summary.merge(
        emp[["UserName"]], on="UserName", how="left",
        validate="one_to_one", indicator=True,
    )
    joined["IsEmployee"] = joined["_merge"].map({"both": "Yes", "left_only": "No"})
    if len(joined) != log["UserName"].nunique():
        raise ValueError("Failure-rate table does not have one row per log username")
    joined["FailureRate"] = joined["Failures"] / joined["TotalAttempts"]
    rates = joined.sort_values(
        ["FailureRate", "TotalAttempts", "UserName"],
        ascending=[False, False, True], kind="mergesort",
    ).reset_index(drop=True)
    top = rates.head(top_n)

    overall = int((log["LoginSuccess"] == "Failure").sum()) / len(log)
    chart = failure_rate_scatter(
        rates, top, overall, "part3_failure_rate_vs_attempts.png"
    )

    table = pd.DataFrame({
        "Rank": range(1, len(top) + 1),
        "UserName": top["UserName"],
        "IsEmployee": top["IsEmployee"],
        "TotalAttempts": top["TotalAttempts"].map(lambda v: f"{v:,}"),
        "Failures": top["Failures"].map(lambda v: f"{v:,}"),
        "FailureRate": top["FailureRate"].map(lambda v: f"{v * 100:.2f}%"),
    })
    n_non_emp = int((rates["IsEmployee"] == "No").sum())
    lines = [
        "",
        "### Failure rate by username",
        "",
        "Failure rate = failed attempts ÷ total attempts, for every username that "
        f"appears in the log ({len(rates):,} usernames, {n_non_emp:,} not in the "
        "employee file). Sorted by failure rate (highest first), then total "
        f"attempts (highest first), then UserName. Top {len(top)}:",
        "",
    ]
    lines += md_table(table)
    lines += [
        "",
        f"For comparison: overall failure rate {overall * 100:.2f}%; median "
        f"failure rate across usernames {rates['FailureRate'].median() * 100:.2f}%; "
        f"median attempts per username {rates['TotalAttempts'].median():,.1f}.",
        "",
        f"![Failure rate vs. login attempts for every username, top {len(top)} "
        f"highlighted]({chart.relative_to(ROOT).as_posix()})",
    ]
    return lines


def post_termination_rows(joined):
    """Log rows (joined to employees) dated one day or more after EndDate.
    Rows with a blank EndDate are removed before any comparison."""
    with_end = joined[joined["EndDate"].notna()]
    return with_end[with_end["EndDate"] < with_end["Date"]].copy()


def part3_post_termination_logins(log, emp):
    """Every login dated one day or more after the employee's EndDate.

    Inner join of log to employees (a login needs an employee record to have an
    EndDate). Rows with a blank EndDate are removed before any comparison.
    """
    joined = log.merge(emp, on="UserName", how="inner", validate="many_to_one")
    has_end = joined["EndDate"].notna()
    with_end = joined[has_end]
    after = post_termination_rows(joined)
    on_end_day = int((with_end["EndDate"] == with_end["Date"]).sum())

    after["EmployeeName"] = after["FirstName"] + " " + after["LastName"]
    result = (
        after.sort_values("LogEntry", kind="mergesort")
        .assign(
            EndDate=lambda d: d["EndDate"].dt.strftime("%Y-%m-%d"),
            LoginDate=lambda d: d["Date"].dt.strftime("%Y-%m-%d"),
        )[["LogEntry", "EmployeeName", "EndDate", "LoginDate", "LoginSuccess"]]
        .reset_index(drop=True)
    )
    path = write_csv(result, "post_termination_logins.csv")

    per_emp = (
        after.groupby("UserName")
        .agg(
            EmployeeName=("EmployeeName", "first"),
            EndDate=("EndDate", "first"),
            FirstLoginAfter=("Date", "min"),
            LastLoginAfter=("Date", "max"),
            Logins=("LogEntry", "size"),
            Successful=("LoginSuccess", lambda s: int((s == "Success").sum())),
        )
        .reset_index()
        .sort_values(["Logins", "UserName"], ascending=[False, True], kind="mergesort")
    )
    for col in ("EndDate", "FirstLoginAfter", "LastLoginAfter"):
        per_emp[col] = per_emp[col].dt.strftime("%Y-%m-%d")
    for col in ("Logins", "Successful"):
        per_emp[col] = per_emp[col].map(lambda v: f"{v:,}")

    lines = [
        "",
        "### Logins after termination",
        "",
        "Logins whose Date is one day or more after the employee's EndDate "
        "(EndDate < login Date). Log joined to the employee file with an inner "
        "join on UserName; employees with a blank EndDate are excluded before "
        "any comparison, not compared. Logins on the EndDate itself are not "
        "included.",
        "",
        f"**Count: {len(result):,} logins by {after['UserName'].nunique():,} "
        "employees**",
        "",
        f"- Joined log rows (employees only): {len(joined):,}",
        f"- Excluded because EndDate is blank: {int((~has_end).sum()):,}",
        f"- Rows with an EndDate that were compared: {len(with_end):,}",
        f"- Logins on the EndDate itself (0 days after, not included): {on_end_day:,}",
        "",
        "Per employee, sorted by logins after EndDate (highest first), then UserName:",
        "",
    ]
    lines += md_table(per_emp)
    lines += [
        "",
        f"Full list, sorted by LogEntry (also saved as `{path.name}`):",
        "",
        "<details>",
        f"<summary>Show all {len(result):,} logins after termination</summary>",
        "",
    ]
    lines += md_table(result)
    lines += ["", "</details>"]
    return lines


INACTIVE_AS_OF = pd.Timestamp("2022-12-01")
INACTIVE_DAYS = 30


def inactive_employee_rows(joined, as_of=INACTIVE_AS_OF, threshold=INACTIVE_DAYS):
    """From log rows joined to employees: (not-terminated rows, last successful
    login per user, users whose last successful login is >= threshold days old)."""
    active = joined[joined["EndDate"].isna() | (joined["EndDate"] > as_of)]
    last = (
        active[active["LoginSuccess"] == "Success"]
        .groupby("UserName")["Date"].max()
        .rename("LastLoginDate")
        .reset_index()
    )
    last["TimeToLogin"] = (as_of - last["LastLoginDate"]).dt.days
    inactive = (
        last[last["TimeToLogin"] >= threshold]
        .sort_values(["TimeToLogin", "UserName"], ascending=[False, True], kind="mergesort")
        .reset_index(drop=True)
    )
    return active, last, inactive


def part3_inactive_employees(log, emp, as_of=INACTIVE_AS_OF, threshold=INACTIVE_DAYS):
    """Not-terminated employees with a login in the data whose last successful
    login is `threshold` or more days before `as_of`.

    Not terminated = blank EndDate, or EndDate after the as-of date.
    A login = a successful attempt (failed attempts do not count).
    """
    joined = log.merge(emp, on="UserName", how="inner", validate="many_to_one")
    n_in_log = joined["UserName"].nunique()
    active, last, inactive = inactive_employee_rows(joined, as_of, threshold)
    n_active = active["UserName"].nunique()
    n_future_end = active.loc[active["EndDate"].notna(), "UserName"].nunique()
    table = inactive.assign(
        LastLoginDate=inactive["LastLoginDate"].dt.strftime("%Y-%m-%d")
    )[["UserName", "LastLoginDate", "TimeToLogin"]]

    as_of_str = as_of.strftime("%Y-%m-%d")
    lines = [
        "",
        f"### Active employees with no login for {threshold}+ days",
        "",
        f"As of {as_of_str}: employees who are not terminated, have at least one "
        f"successful login in the data, and whose last successful login was "
        f"{threshold} or more days before {as_of_str}. TimeToLogin = {as_of_str} "
        "minus LastLoginDate, in days. Sorted by TimeToLogin (highest first), "
        "then UserName.",
        "",
        f"- Not terminated: EndDate is blank, or EndDate is after {as_of_str} "
        "(still employed on the as-of date).",
        "- A login means a successful attempt; failed attempts do not count.",
        "",
        f"- Employees with at least one attempt in the log: {n_in_log:,}",
        f"- Of those, not terminated: {n_active:,} "
        f"(of which EndDate after {as_of_str}: {n_future_end:,})",
        f"- Of those, with at least one successful login: {len(last):,}",
        f"- **No successful login for {threshold}+ days: {len(inactive):,}**",
        "",
    ]
    lines += md_table(table) if len(table) else ["_None._"]
    return lines


def part3_unmatched_logins(log, emp):
    """Login attempts whose UserName is not in the employee file: count,
    success vs. failure, and failures by country.

    Log on the left, employee usernames on the right; keep the rows the join
    could not match (anti-join).
    """
    joined = log.merge(
        emp[["UserName"]], on="UserName", how="left",
        validate="many_to_one", indicator=True,
    )
    unmatched = joined[joined["_merge"] == "left_only"]
    total = len(unmatched)

    by_user = (
        unmatched["UserName"].value_counts()
        .rename_axis("UserName").reset_index(name="Attempts")
        .sort_values(["Attempts", "UserName"], ascending=[False, True], kind="mergesort")
    )
    succ = int((unmatched["LoginSuccess"] == "Success").sum())
    fail = int((unmatched["LoginSuccess"] == "Failure").sum())
    if succ + fail != total:
        raise ValueError("Unmatched successes + failures do not equal the total")

    failures = unmatched[unmatched["LoginSuccess"] == "Failure"]
    by_country = (
        failures["Country"].value_counts()
        .rename_axis("Country").reset_index(name="Failures")
        .sort_values(["Failures", "Country"], ascending=[False, True], kind="mergesort")
        .reset_index(drop=True)
    )
    if int(by_country["Failures"].sum()) != fail:
        raise ValueError("Failures by country do not add up to total failures")

    # Context facts: how these countries look in the log as a whole.
    log_country = log["Country"].value_counts()
    n_whole = int(
        (by_country["Failures"].values
         == log_country.reindex(by_country["Country"]).values).sum()
    )
    absent = [c for c in ("United States", "North Korea")
              if c not in set(failures["Country"])]
    non_us = log[log["Country"] != "United States"]
    non_us_nk = int((non_us["Country"] == "North Korea").sum())
    non_us_unmatched = int(
        ((non_us["Country"] != "North Korea")
         & ~non_us["UserName"].isin(emp["UserName"])).sum()
    )

    fmt = lambda v: f"{v:,}"  # noqa: E731
    lines = [
        "",
        "### Login attempts with no matching employee",
        "",
        "Log rows whose UserName does not appear in employee_data.csv (exact "
        "match). Log joined to employee usernames with a left join; rows the "
        "join could not match are kept.",
        "",
        f"**Attempts with no matching username: {total:,}**",
        "",
    ]
    lines += md_table(by_user.assign(Attempts=by_user["Attempts"].map(fmt)))
    lines += [
        "",
        "**Succeeded vs. failed:**",
        "",
    ]
    lines += md_table(pd.DataFrame(
        [["Success", fmt(succ)], ["Failure", fmt(fail)], ["**Total**", f"**{total:,}**"]],
        columns=["Outcome", "Attempts"],
    ))
    lines += [
        "",
        f"**Failures by country** ({len(by_country):,} countries, sorted by "
        "failures (highest first), then Country; they add up to "
        f"{int(by_country['Failures'].sum()):,}):",
        "",
    ]
    lines += md_table(by_country.assign(Failures=by_country["Failures"].map(fmt)))
    lines += [
        "",
        f"- Dates: {unmatched['Date'].min():%Y-%m-%d} to "
        f"{unmatched['Date'].max():%Y-%m-%d}, on "
        f"{unmatched['Date'].nunique():,} different days.",
        f"- Distinct IP addresses: {unmatched['IPAddress'].nunique():,}.",
        f"- No unmatched failures came from: "
        f"{', '.join(absent) if absent else 'none'}.",
        f"- Countries in this table whose count equals that country's total "
        f"attempts in the whole log: {n_whole:,} of {len(by_country):,}.",
        f"- Attempts from outside the United States in the whole log: "
        f"{len(non_us):,} = {non_us_nk:,} from North Korea + "
        f"{non_us_unmatched:,} from elsewhere with no matching employee + "
        f"{len(non_us) - non_us_nk - non_us_unmatched:,} other.",
    ]
    return lines


def part3_employee_analysis(log, emp):
    """Part 3: employee analysis. Each piece is its own function."""
    lines = []
    lines += part3_employee_logins(log, emp)
    lines += part3_failure_rates(log, emp)
    lines += part3_post_termination_logins(log, emp)
    lines += part3_inactive_employees(log, emp)
    lines += part3_unmatched_logins(log, emp)
    return lines


def part4_log_entry_gaps(log):
    """Missing and duplicate LogEntry numbers between the smallest and largest.

    Compares against the actual values, so file order does not matter. The full
    missing list is saved to missing_log_entries.csv, sorted ascending.
    """
    ids = log["LogEntry"]
    lo, hi = int(ids.min()), int(ids.max())
    expected = hi - lo + 1
    distinct = int(ids.nunique())

    full_range = pd.Series(range(lo, hi + 1), dtype="int64")
    missing = full_range[~full_range.isin(ids)].reset_index(drop=True)
    if len(missing) != expected - distinct:
        raise ValueError(
            f"Missing count {len(missing)} != expected {expected} - distinct {distinct}"
        )
    path = write_csv(missing.to_frame("MissingLogEntry"), "missing_log_entries.csv")

    dup_mask = ids.duplicated(keep=False)
    dup_rows = log.loc[dup_mask].sort_values("LogEntry", kind="mergesort")
    n_dup_values = int(dup_rows["LogEntry"].nunique())

    # Gap breakdown: consecutive missing numbers form one gap.
    gap_id = (missing.diff() != 1).cumsum()
    gap_lengths = missing.groupby(gap_id).size()
    length_counts = (
        gap_lengths.value_counts().sort_index()
        .rename_axis("Missing numbers in gap").reset_index(name="Gaps")
    )

    # Date each missing entry by the entry present just before it.
    present = log[["LogEntry", "Date"]].sort_values("LogEntry", kind="mergesort")
    before = pd.merge_asof(
        missing.to_frame("LogEntry"), present, on="LogEntry",
        direction="backward", allow_exact_matches=False,
    )
    per_date = (
        before["Date"].dt.strftime("%Y-%m-%d").value_counts().sort_index()
        .rename_axis("Date").reset_index(name="Missing")
    )

    fmt = lambda v: f"{v:,}"  # noqa: E731
    lines = [
        "### LogEntry sequence",
        "",
        "LogEntry should increase by exactly 1 for every attempt, with no gaps. "
        "Every number from the smallest to the largest LogEntry was checked "
        "against the values in the log (file order does not matter).",
        "",
        f"- Smallest LogEntry: {lo:,}",
        f"- Largest LogEntry: {hi:,}",
        f"- Expected entries if there were no gaps: {expected:,}",
        f"- Rows in the log: {len(log):,}",
        f"- Distinct LogEntry values: {distinct:,}",
        "",
        f"**Missing LogEntry numbers: {len(missing):,}** "
        f"(full list, sorted ascending, in `{path.name}`)",
        "",
        f"**Duplicate LogEntry values: {n_dup_values:,}**",
        "",
    ]
    if n_dup_values:
        counts = dup_rows["LogEntry"].map(dup_rows["LogEntry"].value_counts())
        lines += md_table(
            dup_rows.assign(Times=counts)[
                ["LogEntry", "Times", "UserName", "Date", "LoginTime", "LoginSuccess"]
            ].assign(Date=lambda d: d["Date"].dt.strftime("%Y-%m-%d"))
        )
        lines += [""]
    if len(missing):
        lines += [
            f"The missing numbers form {len(gap_lengths):,} separate gaps "
            f"(first missing {int(missing.iloc[0]):,}, last missing "
            f"{int(missing.iloc[-1]):,}):",
            "",
        ]
        lines += md_table(length_counts.assign(Gaps=length_counts["Gaps"].map(fmt)))
        lines += [
            "",
            "Missing entries per date (dated by the LogEntry present just before "
            "each missing number):",
            "",
        ]
        lines += md_table(per_date.assign(Missing=per_date["Missing"].map(fmt)))
        lines += [f"| **Total** | **{int(per_date['Missing'].sum()):,}** |"]
    return lines


GAP_WINDOW_ROWS = 250      # rows on each side of a gap used for local shares
GAP_TOP_N = 15             # rows in the gap-neighbor table
GAP_HOUR_NAMES = 3         # top names from the gap-neighbor table checked by hour
GAP_NEAR_MINUTES = 10      # "close to a gap" in the flagged-account table
BURST_SPLIT_DAYS = 14      # gap dates further apart than this start a new burst
BONFERRONI_ALPHA = 0.05


def poisson_tail(k, lam):
    """P(X >= k) for X ~ Poisson(lam)."""
    if k <= 0:
        return 1.0
    term, cdf = math.exp(-lam), 0.0
    for j in range(int(k)):
        cdf += term
        term *= lam / (j + 1)
    return max(0.0, 1.0 - cdf)


def binomial_tail(k, n, p):
    """P(X >= k) for X ~ Binomial(n, p)."""
    return sum(math.comb(n, j) * p ** j * (1 - p) ** (n - j) for j in range(int(k), n + 1))


def gap_context(log):
    """Log sorted by LogEntry, the row positions just before each gap, and the
    gap dates. A gap lies between sorted rows i and i + 1."""
    s = log.sort_values("LogEntry", kind="mergesort").reset_index(drop=True)
    step = s["LogEntry"].diff().to_numpy()[1:]
    before = pd.Series(range(len(step)))[step > 1].to_numpy()
    neighbors = pd.concat([s.iloc[before], s.iloc[before + 1]])
    gap_dates = sorted(set(neighbors["Date"]))
    return {"sorted": s, "before": before, "neighbors": neighbors, "gap_dates": gap_dates}


def part4_gap_neighbors(log, ctx, top_n=GAP_TOP_N, window=GAP_WINDOW_ROWS):
    """Approach 1: how often each username is the row just before or just after
    a gap, compared with its share of the rows around that gap."""
    s, before = ctx["sorted"], ctx["before"]
    users = s["UserName"].to_numpy()
    observed, expected, both, exp_both = {}, {}, {}, {}
    for i in before:
        lo, hi = max(0, i - window + 1), min(len(s), i + 1 + window)
        nearby = pd.Series(list(users[lo:i]) + list(users[i + 2:hi]))
        shares = nearby.value_counts(normalize=True).sort_index()
        prev_u, next_u = users[i], users[i + 1]
        for u in (prev_u, next_u):
            observed[u] = observed.get(u, 0) + 1
        if prev_u == next_u:
            both[prev_u] = both.get(prev_u, 0) + 1
        for u, sh in shares.items():
            expected[u] = expected.get(u, 0.0) + 2 * sh
            exp_both[u] = exp_both.get(u, 0.0) + sh * sh

    attempts = log["UserName"].value_counts()
    t = pd.DataFrame({"UserName": sorted(observed)})
    t["NextToGap"] = t["UserName"].map(observed)
    t["Expected"] = t["UserName"].map(expected).fillna(0.0)
    t["Excess"] = t["NextToGap"] - t["Expected"]
    t["Ratio"] = t["NextToGap"] / t["Expected"]
    t["P"] = [poisson_tail(k, lam) for k, lam in zip(t["NextToGap"], t["Expected"])]
    t["BothSides"] = t["UserName"].map(both).fillna(0).astype("int64")
    t["Attempts"] = t["UserName"].map(attempts)
    t = t.sort_values(
        ["Excess", "P", "UserName"], ascending=[False, True, True], kind="mergesort"
    ).reset_index(drop=True)
    top = t.head(top_n)

    same_adj = users[:-1] == users[1:]
    gaps_same = int(same_adj[before].sum())
    threshold = BONFERRONI_ALPHA / len(t)
    table = pd.DataFrame({
        "UserName": top["UserName"],
        "Next to a gap": top["NextToGap"],
        "Expected": top["Expected"].map(lambda v: f"{v:.2f}"),
        "Excess": top["Excess"].map(lambda v: f"{v:+.2f}"),
        "Ratio": top["Ratio"].map(lambda v: f"{v:.2f}"),
        "P": top["P"].map(lambda v: f"{v:.4f}"),
        "Both sides": top["BothSides"],
        "Attempts": top["Attempts"].map(lambda v: f"{v:,}"),
    })
    lines = [
        "",
        "### Who sits next to the gaps",
        "",
        "Method: for each gap, the log row just before it and the row just after "
        "it (in LogEntry order) are its neighbors. Expected = for each gap, 2 × "
        "the username's share of the rows within "
        f"{window} rows on each side of the gap (the two neighbors excluded), "
        "summed over all gaps. P = probability of at least that many "
        "neighbor appearances by chance (Poisson). Sorted by Excess (Next to a "
        "gap − Expected, highest first), then P, then UserName.",
        "",
        f"- Gaps: {len(before):,}; neighbor rows: {2 * len(before):,}; usernames "
        f"next to at least one gap: {len(t):,}",
        f"- Multiple-test threshold for P ({BONFERRONI_ALPHA} ÷ {len(t):,} "
        f"usernames, Bonferroni): {threshold:.6f}",
        f"- Same username on both sides of a gap: {gaps_same:,} of {len(before):,} "
        f"gaps ({gaps_same / len(before) * 100:.2f}%); expected from local "
        f"shares: {sum(exp_both.values()):.2f}; share of all consecutive row "
        f"pairs in the log with the same username: {same_adj.mean() * 100:.2f}%",
        "",
        f"Top {len(top)}:",
        "",
    ]
    lines += md_table(table)
    return lines, list(top["UserName"])


def part4_gap_hour_activity(log, ctx, names):
    """Approach 3: each user's attempts in the date-hours that contain gap
    neighbors, compared with that user's own usual rate for the same weekday
    and hour on dates without gaps."""
    gap_dates = set(ctx["gap_dates"])
    nb = ctx["neighbors"]
    cells = (
        pd.DataFrame({"Date": nb["Date"].to_numpy(), "Hour": nb["LoginDateTime"].dt.hour.to_numpy()})
        .drop_duplicates().sort_values(["Date", "Hour"]).reset_index(drop=True)
    )
    cells["Wd"] = cells["Date"].dt.dayofweek

    d = log[["UserName", "Date"]].copy()
    d["Hour"] = log["LoginDateTime"].dt.hour
    d["Wd"] = log["Date"].dt.dayofweek
    d["GapDate"] = d["Date"].isin(gap_dates)
    in_cell = d.merge(cells[["Date", "Hour"]].assign(InCell=True), on=["Date", "Hour"], how="left")
    d["InCell"] = in_cell["InCell"].fillna(False).to_numpy(dtype=bool)

    days = pd.DataFrame({"Date": pd.date_range(log["Date"].min(), log["Date"].max())})
    days["Wd"] = days["Date"].dt.dayofweek
    base_days = days[~days["Date"].isin(gap_dates)].groupby("Wd").size()
    # Per (weekday, hour): how many gap cells, and how many gap-date hours that are not cells.
    n_cells = cells.groupby(["Wd", "Hour"]).size()
    gap_days_wd = days[days["Date"].isin(gap_dates)].groupby("Wd").size()
    n_other = pd.Series(
        {(wd, h): gap_days_wd.get(wd, 0) - n_cells.get((wd, h), 0)
         for wd in range(7) for h in range(24)}
    )

    rates = (
        d[~d["GapDate"]].groupby(["UserName", "Wd", "Hour"]).size().rename("n").reset_index()
    )
    rates["rate"] = rates["n"] / rates["Wd"].map(base_days)
    keys = pd.MultiIndex.from_frame(rates[["Wd", "Hour"]])
    rates["w_cell"] = n_cells.reindex(keys, fill_value=0).to_numpy()
    rates["w_other"] = n_other.reindex(keys, fill_value=0).to_numpy()
    exp_cell = (rates["rate"] * rates["w_cell"]).groupby(rates["UserName"]).sum()
    exp_other = (rates["rate"] * rates["w_other"]).groupby(rates["UserName"]).sum()
    obs_cell = d[d["InCell"]].groupby("UserName").size()
    obs_other = d[d["GapDate"] & ~d["InCell"]].groupby("UserName").size()

    r = pd.DataFrame(index=sorted(log["UserName"].unique()))
    r["InGapHours"] = obs_cell.reindex(r.index, fill_value=0)
    r["ExpectedGapHours"] = exp_cell.reindex(r.index, fill_value=0.0)
    r["OtherHours"] = obs_other.reindex(r.index, fill_value=0)
    r["ExpectedOtherHours"] = exp_other.reindex(r.index, fill_value=0.0)
    eligible = r[r["ExpectedGapHours"] >= 5].copy()
    eligible["RatioGap"] = eligible["InGapHours"] / eligible["ExpectedGapHours"]

    rows = []
    for u in names:
        x = r.loc[u]
        ratio_gap = x["InGapHours"] / x["ExpectedGapHours"] if x["ExpectedGapHours"] else float("nan")
        ratio_other = x["OtherHours"] / x["ExpectedOtherHours"] if x["ExpectedOtherHours"] else float("nan")
        pct = (eligible["RatioGap"] < ratio_gap).mean() * 100 if u in eligible.index else float("nan")
        rows.append([
            u, f"{int(x['InGapHours']):,}", f"{x['ExpectedGapHours']:.2f}",
            f"{ratio_gap:.2f}", f"{ratio_other:.2f}", f"{pct:.1f}",
        ])
    table = pd.DataFrame(rows, columns=[
        "UserName", "Attempts in gap hours", "Expected", "Ratio, gap hours",
        "Ratio, other hours of gap dates", "Percentile of gap-hour ratio",
    ])
    q = eligible["RatioGap"]
    lines = [
        "",
        "### Activity in the gap hours",
        "",
        f"Method: gap hours = every date-and-hour that contains a gap neighbor "
        f"({len(cells):,} hours on {len(gap_dates):,} gap dates). Expected = the "
        "user's own average attempts for the same weekday and hour on dates "
        "without gaps, summed over those hours. Other hours = the remaining "
        "hours of the gap dates, with expected computed the same way. "
        "Percentile = share of users (with at least 5 expected attempts in gap "
        "hours) whose gap-hour ratio is lower. Names: the top "
        f"{len(names)} of the table above.",
        "",
        f"- Users with at least 5 expected attempts in gap hours: {len(eligible):,}; "
        f"gap-hour ratio median {q.median():.3f}, 10th percentile "
        f"{q.quantile(0.1):.3f}, 90th percentile {q.quantile(0.9):.3f}",
        f"- All users: {int(r['InGapHours'].sum()):,} attempts in gap hours; "
        f"expected {r['ExpectedGapHours'].sum():,.1f}",
        "",
    ]
    lines += md_table(table)
    return lines


def part4_gap_date_share(log, emp, ctx, top_n=10):
    """Each user's share of active days (days with a successful login) that
    fall on gap dates, compared with the share across all users."""
    gap_dates = set(ctx["gap_dates"])
    ud = log.loc[log["LoginSuccess"] == "Success", ["UserName", "Date"]].drop_duplicates()
    ud["Gap"] = ud["Date"].isin(gap_dates)
    per = ud.groupby("UserName").agg(
        ActiveDays=("Date", "size"), GapDays=("Gap", "sum")
    ).reset_index()
    p0 = float(ud["Gap"].mean())
    per["Share"] = per["GapDays"] / per["ActiveDays"]
    per["Ratio"] = per["Share"] / p0
    per["P"] = [binomial_tail(k, n, p0) for k, n in zip(per["GapDays"], per["ActiveDays"])]
    per = per.sort_values(
        ["P", "Ratio", "UserName"], ascending=[True, False, True], kind="mergesort"
    ).reset_index(drop=True)
    top = per.head(top_n)
    mostly = per[per["Share"] >= 0.5]
    all_gap = sorted(per.loc[per["GapDays"] == len(gap_dates), "UserName"])
    logged_days = log["Date"].nunique()

    table = pd.DataFrame({
        "UserName": top["UserName"],
        "Active days": top["ActiveDays"],
        "On gap dates": top["GapDays"],
        "Other days": top["ActiveDays"] - top["GapDays"],
        "Share": top["Share"].map(lambda v: f"{v * 100:.2f}%"),
        "Ratio to typical": top["Ratio"].map(lambda v: f"{v:.2f}"),
        "P": top["P"].map(lambda v: f"{v:.4f}"),
    })
    lines = [
        "",
        "### Activity on the gap dates",
        "",
        "Method: an active day is a date with at least one successful login. "
        "Share = the user's active days that fall on gap dates ÷ the user's "
        "active days. Typical = the same share across all users' active days. "
        "P = probability of at least that many gap-date active days by chance "
        "(binomial, with the typical share). Sorted by P (lowest first), then "
        "Ratio (highest first), then UserName.",
        "",
        f"- Gap dates: {', '.join(d.strftime('%Y-%m-%d') for d in sorted(gap_dates))}",
        f"- Gap dates are {len(gap_dates):,} of {logged_days:,} logged days "
        f"({len(gap_dates) / logged_days * 100:.2f}%); typical share of active "
        f"days on gap dates: {p0 * 100:.2f}%; median user share: "
        f"{per['Share'].median() * 100:.2f}%",
        f"- Users with at least one successful login: {len(per):,}; "
        f"multiple-test threshold for P ({BONFERRONI_ALPHA} ÷ {len(per):,}, "
        f"Bonferroni): {BONFERRONI_ALPHA / len(per):.6f}",
        f"- Users with half or more of their active days on gap dates: "
        f"{len(mostly):,}"
        + (f" ({', '.join(mostly['UserName'])})" if len(mostly) else ""),
        f"- Users active on all {len(gap_dates):,} gap dates: {len(all_gap):,}"
        + (f" ({', '.join(all_gap)})" if all_gap else ""),
        "",
        f"Top {len(top)}:",
        "",
    ]
    lines += md_table(table)
    return lines


def flagged_accounts(log, emp):
    """Accounts flagged in Part 3, with the reason: not in the employee file,
    logins after termination, or inactive 30+ days."""
    joined = log.merge(emp, on="UserName", how="inner", validate="many_to_one")
    reasons = {}
    for u in sorted(set(log["UserName"]) - set(emp["UserName"])):
        reasons.setdefault(u, []).append("not in employee file")
    for u in sorted(post_termination_rows(joined)["UserName"].unique()):
        reasons.setdefault(u, []).append("logins after termination")
    _, _, inactive = inactive_employee_rows(joined)
    for row in inactive.itertuples(index=False):
        reasons.setdefault(row.UserName, []).append(f"inactive {row.TimeToLogin} days")
    return {u: "; ".join(r) for u, r in sorted(reasons.items())}


def part4_flagged_accounts(log, emp, ctx, near=GAP_NEAR_MINUTES):
    """The Part 3 flagged accounts: activity on gap dates, closeness in time to
    the gaps, and activity in each burst of gap dates."""
    gap_dates = sorted(ctx["gap_dates"])
    nb = ctx["neighbors"]
    gap_times = nb["LoginDateTime"].sort_values().to_numpy()
    nb_ids = set(nb["LogEntry"])

    def minutes_to_gap(times):
        times = pd.Series(times).to_numpy()
        idx = gap_times.searchsorted(times)
        lo = gap_times[(idx - 1).clip(0, len(gap_times) - 1)]
        hi = gap_times[idx.clip(0, len(gap_times) - 1)]
        diff = pd.Series(abs(times - lo)).combine(pd.Series(abs(hi - times)), min)
        return diff.dt.total_seconds() / 60

    baseline = float((minutes_to_gap(log["LoginDateTime"]) <= near).mean())

    # Bursts: consecutive gap dates more than BURST_SPLIT_DAYS apart start a new burst.
    bursts, start = [], gap_dates[0]
    for prev, cur in zip(gap_dates, gap_dates[1:] + [None]):
        if cur is None or (cur - prev).days > BURST_SPLIT_DAYS:
            bursts.append((start, prev))
            start = cur

    flags = flagged_accounts(log, emp)
    end_dates = emp.set_index("UserName")["EndDate"]
    rows, burst_rows = [], []
    for u, why in flags.items():
        d = log[log["UserName"] == u]
        on_gap = d[d["Date"].isin(set(gap_dates))]
        mins = minutes_to_gap(d["LoginDateTime"])
        end = end_dates.get(u, pd.NaT)
        rows.append([
            u, why, end.strftime("%Y-%m-%d") if pd.notna(end) else "",
            f"{len(d):,}", on_gap["Date"].nunique(),
            on_gap.loc[on_gap["LoginSuccess"] == "Success", "Date"].nunique(),
            f"{len(on_gap):,}", int(d["LogEntry"].isin(nb_ids).sum()),
            f"{mins.min():.1f}", f"{int((mins <= near).sum()):,}",
            f"{(mins <= near).mean() * 100:.2f}%",
        ])
        countries = (
            d["Country"].value_counts().rename_axis("C").reset_index(name="n")
            .sort_values(["n", "C"], ascending=[False, True], kind="mergesort").head(3)
        )
        row = [u, f"{d['Date'].min():%Y-%m-%d}", f"{d['Date'].max():%Y-%m-%d}",
               d["Date"].nunique()]
        for b0, b1 in bursts:
            inb = d["Date"].between(b0, b1)
            row += [d.loc[inb, "Date"].nunique(), f"{int(inb.sum()):,}"]
        row.append(", ".join(f"{c} {n:,}" for c, n in zip(countries["C"], countries["n"])))
        burst_rows.append(row)

    t1 = pd.DataFrame(rows, columns=[
        "UserName", "Part 3 flag", "EndDate", "Attempts", "Gap dates with any attempt",
        "Gap dates with a success", "Attempts on gap dates", "Rows next to a gap",
        "Nearest login to a gap (min)", f"Attempts within {near} min of a gap",
        f"Share within {near} min",
    ])
    burst_cols = []
    for k, _ in enumerate(bursts):
        name = chr(ord("A") + k)
        burst_cols += [f"Burst {name} days", f"Burst {name} attempts"]
    t2 = pd.DataFrame(burst_rows, columns=[
        "UserName", "First login", "Last login", "Active days", *burst_cols, "Top countries",
    ])
    burst_desc = "; ".join(
        f"Burst {chr(ord('A') + k)} = {b0:%Y-%m-%d} to {b1:%Y-%m-%d} "
        f"({(b1 - b0).days + 1} days, "
        f"{sum(1 for g in gap_dates if b0 <= g <= b1)} gap dates)"
        for k, (b0, b1) in enumerate(bursts)
    )
    lines = [
        "",
        "### Part 3 flagged accounts and the gaps",
        "",
        "Accounts: every username flagged in Part 3 (not in the employee file, "
        "logins after termination, or inactive 30+ days). Nearest login to a "
        "gap = minutes from any of the account's attempts to the nearest gap "
        "neighbor's timestamp (0 for an account that is itself a gap neighbor). "
        f"Share within {near} min is not adjusted for time of day.",
        "",
        f"- Share of all attempts in the log within {near} min of a gap neighbor: "
        f"{baseline * 100:.2f}%",
        "",
    ]
    lines += md_table(t1)
    lines += [
        "",
        f"Activity in each burst of gap dates (gap dates more than "
        f"{BURST_SPLIT_DAYS} days apart start a new burst). {burst_desc}.",
        "",
    ]
    lines += md_table(t2)
    return lines


def part4_data_integrity(log, emp):
    """Part 4: data integrity. Each piece is its own function."""
    lines = []
    lines += part4_log_entry_gaps(log)
    ctx = gap_context(log)
    neighbor_lines, top_names = part4_gap_neighbors(log, ctx)
    lines += neighbor_lines
    lines += part4_gap_hour_activity(log, ctx, top_names[:GAP_HOUR_NAMES])
    lines += part4_gap_date_share(log, emp, ctx)
    lines += part4_flagged_accounts(log, emp, ctx)
    return lines


# Company holidays in 2022 (closed): name, date, expected weekday.
HOLIDAYS = [
    ("Memorial Day", "2022-05-30", "Monday"),
    ("Independence Day", "2022-07-04", "Monday"),
    ("Labor Day", "2022-09-05", "Monday"),
    ("Thanksgiving", "2022-11-24", "Thursday"),
]
HOLIDAY_EXCLUDE_COUNTRY = ("Independence Day", "North Korea")
BASELINE_COLOR = "#d9d9d9"


def daily_attempts(log):
    """Login attempts per calendar date across the whole log range (0 if none)."""
    days = pd.date_range(log["Date"].min(), log["Date"].max())
    return log.groupby("Date").size().reindex(days, fill_value=0)


def same_weekday_baseline(daily, date, exclude):
    """Mean of `daily` on the same weekday as `date`, leaving out `exclude` dates."""
    pool = daily[(daily.index.dayofweek == date.dayofweek) & ~daily.index.isin(exclude)]
    return float(pool.mean()), len(pool)


def holiday_chart(rows, split, name):
    """Grouped bars per holiday: actual vs. baseline. The holiday in `split`
    has its actual bar divided into (other, excluded-country) attempts."""
    labels = [r["Holiday"] for r in rows]
    x = pd.Series(range(len(rows)), dtype="float64")
    w = 0.38
    fig, ax = plt.subplots(figsize=(8, 4.8))
    plt.rcParams["hatch.linewidth"] = 1.2
    other_label, excl_label = split["labels"]
    actual = [r["ActualLogins"] for r in rows]
    base = [r["Baseline"] for r in rows]
    lower = [split["other"] if r["Holiday"] == split["holiday"] else a
             for r, a in zip(rows, actual)]
    ax.bar(x - w / 2, lower, w, color=SERIES_COLOR, zorder=2, label=other_label)
    upper = [a - lo for a, lo in zip(actual, lower)]
    ax.bar(x - w / 2, upper, w, bottom=lower, color=SERIES_COLOR, hatch="///",
           edgecolor="white", linewidth=0, zorder=2, label=excl_label)
    ax.bar(x + w / 2, base, w, color=BASELINE_COLOR, zorder=2,
           label="Baseline: same-weekday mean")
    top = max(max(actual), max(base))
    for xi, r in zip(x, rows):
        text = f"{r['ActualLogins']:,}"
        if r["Holiday"] == split["holiday"]:
            text += f"\n({split['excluded']:,} from {split['country']})"
        ax.annotate(text, xy=(xi - w / 2, r["ActualLogins"]), xytext=(0, 3),
                    textcoords="offset points", ha="center", va="bottom",
                    color=TEXT_PRIMARY, fontsize=9)
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels)
    ax.set_ylim(0, top * 1.22)
    ax.set_title("Holiday login attempts vs. same-weekday baseline",
                 loc="left", color=TEXT_PRIMARY, fontsize=12)
    ax.set_ylabel("Login attempts", color=TEXT_SECONDARY)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="y", color=GRID_COLOR, linewidth=0.8, zorder=0)
    ax.tick_params(colors=TEXT_SECONDARY, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS_COLOR)
    ax.legend(loc="upper right", frameon=False, labelcolor=TEXT_SECONDARY,
              fontsize=9, ncol=3, bbox_to_anchor=(1, 1.0))
    fig.tight_layout()
    return save_chart(fig, name)


def part5_holidays(log, emp):
    """Part 5: holiday login attempts vs. the mean of the same weekday on all
    non-holiday dates in the log."""
    dates = {name: pd.Timestamp(d) for name, d, _ in HOLIDAYS}
    for name, d, weekday in HOLIDAYS:
        ts = dates[name]
        if not (log["Date"].min() <= ts <= log["Date"].max()):
            raise ValueError(f"{name} {d} is outside the log's date range")
        if ts.day_name() != weekday:
            raise ValueError(f"{name} {d} is a {ts.day_name()}, not a {weekday}")
    holiday_set = set(dates.values())
    daily = daily_attempts(log)
    split_holiday, country = HOLIDAY_EXCLUDE_COUNTRY
    daily_excl = daily_attempts(log[log["Country"] != country]).reindex(daily.index, fill_value=0)

    def method(n, weekday, extra=""):
        return (
            f"Mean attempts on the same weekday, all dates "
            f"{daily.index.min():%Y-%m-%d} to {daily.index.max():%Y-%m-%d} except "
            f"the {len(HOLIDAYS)} holidays (n = {n} {weekday}s){extra}"
        )

    rows = []
    for name, _, _ in HOLIDAYS:
        ts = dates[name]
        base, n = same_weekday_baseline(daily, ts, holiday_set)
        rows.append({"Holiday": name, "Date": ts, "ActualLogins": int(daily[ts]),
                     "Baseline": base, "Method": method(n, ts.day_name())})
        if name == split_holiday:
            base_x, n_x = same_weekday_baseline(daily_excl, ts, holiday_set)
            rows.append({
                "Holiday": f"{name} (excl. {country})", "Date": ts,
                "ActualLogins": int(daily_excl[ts]), "Baseline": base_x,
                "Method": method(n_x, ts.day_name(),
                                 f"; {country} attempts removed from all days"),
            })

    summary = pd.DataFrame({
        "Holiday": [r["Holiday"] for r in rows],
        "Date": [r["Date"].strftime("%Y-%m-%d") for r in rows],
        "Weekday": [r["Date"].day_name() for r in rows],
        "ActualLogins": [r["ActualLogins"] for r in rows],
        "Baseline": [round(r["Baseline"], 2) for r in rows],
        "Difference": [round(r["ActualLogins"] - r["Baseline"], 2) for r in rows],
        "PctOfBaseline": [round(r["ActualLogins"] / r["Baseline"] * 100, 2) for r in rows],
        "BaselineMethod": [r["Method"] for r in rows],
    })
    path = write_csv(summary, "holiday_summary.csv", float_format="%.2f")

    main_rows = [r for r in rows if r["Holiday"] in dates]
    split_row = next(r for r in rows if r["Holiday"] == f"{split_holiday} (excl. {country})")
    split = {
        "holiday": split_holiday, "country": country,
        "other": split_row["ActualLogins"],
        "excluded": int(daily[dates[split_holiday]]) - split_row["ActualLogins"],
        "labels": (f"Actual: not from {country}", f"Actual: from {country}"),
    }
    chart = holiday_chart(main_rows, split, "part5_holidays_vs_baseline.png")

    counts = {}
    for name, _, _ in HOLIDAYS:
        wd = dates[name].day_name()
        counts[wd] = same_weekday_baseline(daily, dates[name], holiday_set)[1]
    count_text = ", ".join(f"{n} {wd}s" for wd, n in counts.items())
    table = summary.drop(columns="BaselineMethod").assign(
        ActualLogins=lambda d: d["ActualLogins"].map(lambda v: f"{v:,}"),
        Baseline=lambda d: d["Baseline"].map(lambda v: f"{v:,.2f}"),
        Difference=lambda d: d["Difference"].map(lambda v: f"{v:+,.2f}"),
        PctOfBaseline=lambda d: d["PctOfBaseline"].map(lambda v: f"{v:.2f}%"),
    )
    lines = [
        f"Baseline: mean login attempts on the same weekday across all dates in "
        f"the log except the {len(HOLIDAYS)} holidays ({count_text}). "
        f"Saved as `{path.name}`.",
        "",
    ]
    lines += md_table(table)
    lines += [
        "",
        f"![Holiday logins vs. same-weekday baseline]({chart.relative_to(ROOT).as_posix()})",
    ]
    return lines


BREAKDOWN_HOLIDAY = "Independence Day"
BREAKDOWN_TOP_N = 10


def outcome_breakdown(df, keys):
    """Attempts, successes and failures per group of `keys`."""
    return (
        df.assign(
            S=(df["LoginSuccess"] == "Success").astype("int64"),
            F=(df["LoginSuccess"] == "Failure").astype("int64"),
        )
        .groupby(keys)
        .agg(Attempts=("LogEntry", "size"), Successes=("S", "sum"), Failures=("F", "sum"))
        .reset_index()
    )


def part5_independence_day_breakdown(log, holiday=BREAKDOWN_HOLIDAY, top_n=BREAKDOWN_TOP_N):
    """Attempts by UserName + Country on one holiday, compared with the average
    for the same pair on the same weekday on all non-holiday dates."""
    dates = {name: pd.Timestamp(d) for name, d, _ in HOLIDAYS}
    day = dates[holiday]
    calendar = pd.date_range(log["Date"].min(), log["Date"].max())
    normal = [d for d in calendar
              if d.dayofweek == day.dayofweek and d not in set(dates.values())]
    n_days = len(normal)
    keys = ["UserName", "Country"]

    on_day = outcome_breakdown(log[log["Date"] == day], keys)
    usual = outcome_breakdown(log[log["Date"].isin(normal)], keys)
    for c in ("Attempts", "Successes", "Failures"):
        usual[c] = usual[c] / n_days
    usual = usual.rename(columns={
        "Attempts": "AvgAttempts", "Successes": "AvgSuccesses", "Failures": "AvgFailures",
    })

    joined = on_day.merge(usual, on=keys, how="left", validate="one_to_one", indicator=True)
    unseen = joined["_merge"] == "left_only"
    for c in ("AvgAttempts", "AvgSuccesses", "AvgFailures"):
        # A pair with no rows on any normal day averaged zero attempts there.
        joined.loc[unseen, c] = 0.0
        if joined[c].isna().any():
            raise ValueError(f"Unexpected null in {c} after the join")
    joined["Difference"] = joined["Attempts"] - joined["AvgAttempts"]
    joined = joined.sort_values(
        ["Attempts", "UserName", "Country"], ascending=[False, True, True], kind="mergesort"
    ).reset_index(drop=True)

    absent = usual.merge(on_day[keys], on=keys, how="left", indicator=True)
    absent = absent[absent["_merge"] == "left_only"]

    weekday = day.day_name()
    cols = ["UserName", "Country", "Attempts", "Successes", "Failures",
            f"{weekday} avg attempts", f"{weekday} avg successes",
            f"{weekday} avg failures", "Difference (attempts)"]

    def fmt_rows(df):
        return pd.DataFrame({
            cols[0]: df["UserName"], cols[1]: df["Country"],
            cols[2]: df["Attempts"].map(lambda v: f"{int(v):,}"),
            cols[3]: df["Successes"].map(lambda v: f"{int(v):,}"),
            cols[4]: df["Failures"].map(lambda v: f"{int(v):,}"),
            cols[5]: df["AvgAttempts"].map(lambda v: f"{v:,.2f}"),
            cols[6]: df["AvgSuccesses"].map(lambda v: f"{v:,.2f}"),
            cols[7]: df["AvgFailures"].map(lambda v: f"{v:,.2f}"),
            cols[8]: df["Difference"].map(lambda v: f"{v:+,.2f}"),
        })

    def summary_row(label, country, df, actual=True):
        a = [int(df[c].sum()) if actual else 0 for c in ("Attempts", "Successes", "Failures")]
        m = [float(df[c].sum()) for c in ("AvgAttempts", "AvgSuccesses", "AvgFailures")]
        return [label, country, f"{a[0]:,}", f"{a[1]:,}", f"{a[2]:,}",
                f"{m[0]:,.2f}", f"{m[1]:,.2f}", f"{m[2]:,.2f}", f"{a[0] - m[0]:+,.2f}"]

    top, rest = joined.head(top_n), joined.iloc[top_n:]
    visible = fmt_rows(top)
    extra = []
    if len(rest):
        extra.append(summary_row(f"Other {len(rest):,} pairs on {day:%Y-%m-%d}", "", rest))
    extra.append(summary_row(
        f"{len(absent):,} pairs seen on normal {weekday}s, none on {day:%Y-%m-%d}", "",
        absent, actual=False))
    all_pairs = pd.concat([joined, absent.assign(Attempts=0, Successes=0, Failures=0)])
    extra.append(summary_row("**Total**", "", all_pairs))
    visible = pd.concat([visible, pd.DataFrame(extra, columns=cols)], ignore_index=True)

    nk = log[log["Country"] == "North Korea"]
    nk_dates = nk.groupby("Date").agg(
        n=("LogEntry", "size"), users=("UserName", lambda u: ", ".join(sorted(set(u)))),
        fails=("LoginSuccess", lambda x: int((x == "Failure").sum())),
    )
    other_dates = [d for d in nk_dates.index if d != day]
    nk_text = "; ".join(
        f"{d:%Y-%m-%d}: {r.n:,} attempts by {r.users}, {r.fails:,} failures"
        for d, r in nk_dates.iterrows()
    ) or "none"

    lines = [
        "",
        f"### {holiday} by username and country",
        "",
        f"Attempts on {day:%Y-%m-%d} for each UserName + Country pair, compared "
        f"with that pair's average on the {n_days} normal {weekday}s (all "
        f"{weekday}s in the log except the holidays; a {weekday} with no attempts "
        f"counts as 0). Sorted by attempts (highest first), then UserName, then "
        "Country.",
        "",
        f"- North Korea attempts by date: {nk_text}. "
        f"Dates other than {day:%Y-%m-%d} with North Korea attempts: "
        f"{len(other_dates):,}.",
        f"- Pairs with attempts on {day:%Y-%m-%d}: {len(joined):,} "
        f"({joined['UserName'].nunique():,} usernames); of these, never seen on a "
        f"normal {weekday}: {int(unseen.sum()):,}",
        "",
        f"Top {len(top)} pairs, then the rest added up:",
        "",
    ]
    lines += md_table(visible)
    lines += [
        "",
        "<details>",
        f"<summary>Show all {len(joined):,} pairs with attempts on {day:%Y-%m-%d}</summary>",
        "",
    ]
    lines += md_table(fmt_rows(joined))
    lines += ["", "</details>"]
    return lines


def part5_holidays_all(log, emp):
    """Part 5: holidays. Each piece is its own function."""
    lines = []
    lines += part5_holidays(log, emp)
    lines += part5_independence_day_breakdown(log)
    return lines


TRAVEL_COUNTRY = "United States"
EARTH_RADIUS_MILES = 3958.8
TRAVEL_MPH = 60
TRAVEL_MIN_MILES = 25
TRAVEL_REASON = (
    "faster than anyone could drive, so the trip would require a flight. The "
    f"{TRAVEL_MIN_MILES}-mile minimum stops small differences in approximate "
    "coordinates from creating flags."
)


def haversine_miles(lat1, lon1, lat2, lon2):
    """Great-circle distance in miles between two sets of coordinates."""
    la1, lo1, la2, lo2 = (pd.Series(v).to_numpy(dtype="float64") * math.pi / 180
                          for v in (lat1, lon1, lat2, lon2))
    a = ((pd.Series(la2 - la1) / 2).map(math.sin) ** 2
         + pd.Series(la1).map(math.cos) * pd.Series(la2).map(math.cos)
         * (pd.Series(lo2 - lo1) / 2).map(math.sin) ** 2)
    return 2 * EARTH_RADIUS_MILES * a.map(lambda v: math.asin(math.sqrt(v)))


def us_login_pairs(log, country=TRAVEL_COUNTRY):
    """Every consecutive pair of a user's logins in `country` (all attempts),
    sorted by UserName, LoginDateTime, then LogEntry."""
    d = (
        log[log["Country"] == country]
        .sort_values(["UserName", "LoginDateTime", "LogEntry"], kind="mergesort")
        .reset_index(drop=True)
    )
    cols = ["LogEntry", "LoginDateTime", "Date", "State", "Latitude", "Longitude", "LoginSuccess"]
    prev = d[cols].shift(1)
    same_user = d["UserName"].eq(d["UserName"].shift(1))
    p = pd.concat(
        [d[["UserName"]],
         prev.add_suffix("1"),
         d[cols].add_suffix("2")],
        axis=1,
    )[same_user].reset_index(drop=True)
    expected = len(d) - d["UserName"].nunique()
    if len(p) != expected:
        raise ValueError(f"{len(p)} pairs, expected {expected}")
    p["LogEntry1"] = p["LogEntry1"].astype("int64")
    p["DistanceMiles"] = haversine_miles(
        p["Latitude1"], p["Longitude1"], p["Latitude2"], p["Longitude2"]
    ).to_numpy()
    p["HoursElapsed"] = (p["LoginDateTime2"] - p["LoginDateTime1"]).dt.total_seconds() / 3600
    # No real speed exists when no time passed: leave it blank, not 0 or infinity.
    moving = p["HoursElapsed"] > 0
    p["ImpliedMPH"] = (p["DistanceMiles"] / p["HoursElapsed"]).where(moving)
    if p.loc[moving, "ImpliedMPH"].isna().any():
        raise ValueError("Missing speed for a pair with time elapsed")
    p["SameDay"] = (p["Date1"] == p["Date2"]).map({True: "Yes", False: "No"})
    return d, p


def travel_chart(pairs, flagged, name):
    """Scatter of hours elapsed (log x) vs. miles, all pairs gray, flagged
    pairs highlighted, and the flag threshold as a line."""
    shown = pairs[pairs["HoursElapsed"] > 0]
    gray = shown[["HoursElapsed", "DistanceMiles"]].drop_duplicates()
    hi = flagged[flagged["HoursElapsed"] > 0]
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(gray["HoursElapsed"], gray["DistanceMiles"], s=6, color=CONTEXT_COLOR,
               linewidths=0, zorder=2, rasterized=True, label="All U.S. login pairs")
    ax.scatter(hi["HoursElapsed"], hi["DistanceMiles"], s=36, color=SERIES_COLOR,
               edgecolors="white", linewidths=0.8, zorder=4,
               label=f"Flagged (> {TRAVEL_MPH} mph and > {TRAVEL_MIN_MILES} mi)")
    x_min = float(shown["HoursElapsed"].min())
    x_max = float(shown["HoursElapsed"].max()) * 1.3
    y_max = float(pairs["DistanceMiles"].max()) * 1.15
    knee = TRAVEL_MIN_MILES / TRAVEL_MPH
    xs = [x_min * 0.8, knee, y_max / TRAVEL_MPH]
    ys = [TRAVEL_MIN_MILES, TRAVEL_MIN_MILES, y_max]
    ax.plot(xs, ys, color=TEXT_SECONDARY, linestyle="--", linewidth=1.2, zorder=3,
            label="Threshold")
    ax.annotate(f"{TRAVEL_MPH} mph", xy=(y_max * 0.55 / TRAVEL_MPH, y_max * 0.55),
                xytext=(-6, 0), textcoords="offset points", ha="right", va="center",
                color=TEXT_SECONDARY, fontsize=9,
                bbox=dict(boxstyle="square,pad=0.2", facecolor="white", edgecolor="none"))
    for user, g in hi.groupby("UserName"):
        first = g.sort_values(["HoursElapsed", "DistanceMiles"], ascending=[True, False]).iloc[0]
        ax.annotate(f"{user} ({len(g):,} flagged)", xy=(first["HoursElapsed"], first["DistanceMiles"]),
                    xytext=(-10, 0), textcoords="offset points", ha="right", va="center",
                    color=TEXT_PRIMARY, fontsize=9,
                    bbox=dict(boxstyle="square,pad=0.2", facecolor="white", edgecolor="none"))
    ax.set_xscale("log")
    ax.set_xlim(x_min * 0.8, x_max)
    ax.set_ylim(0, y_max)
    ticks = [1 / 3600, 1 / 60, 1, 24, 24 * 7]
    ax.set_xticks([t for t in ticks if x_min * 0.8 <= t <= x_max])
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
        lambda v, _: {1 / 3600: "1 sec", 1 / 60: "1 min", 1: "1 hour",
                      24: "1 day", 24 * 7: "1 week"}.get(v, "")))
    ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_title("Distance vs. time between consecutive U.S. logins",
                 loc="left", color=TEXT_PRIMARY, fontsize=12)
    ax.set_xlabel("Time elapsed (log scale)", color=TEXT_SECONDARY)
    ax.set_ylabel("Distance (miles)", color=TEXT_SECONDARY)
    ax.grid(color=GRID_COLOR, linewidth=0.8, zorder=0)
    ax.tick_params(colors=TEXT_SECONDARY, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS_COLOR)
    ax.legend(loc="center left", frameon=False, labelcolor=TEXT_SECONDARY, fontsize=9)
    fig.tight_layout()
    return save_chart(fig, name)


def part6_travel_distance(log, emp, mph=TRAVEL_MPH, min_miles=TRAVEL_MIN_MILES):
    """Part 6: implied travel speed between each user's consecutive U.S.
    logins; flag pairs faster than `mph` over more than `min_miles`."""
    logins, pairs = us_login_pairs(log)
    zero = pairs["HoursElapsed"] == 0
    simultaneous = zero & (pairs["DistanceMiles"] > min_miles)
    fast = (~zero) & (pairs["ImpliedMPH"] > mph) & (pairs["DistanceMiles"] > min_miles)
    flagged = pairs[fast | simultaneous].sort_values(
        ["UserName", "LoginDateTime1", "LogEntry1"], kind="mergesort"
    ).reset_index(drop=True)

    out = pd.DataFrame({
        "UserName": flagged["UserName"],
        "LogEntry1": flagged["LogEntry1"],
        "LogEntry2": flagged["LogEntry2"],
        "LoginDateTime1": flagged["LoginDateTime1"].dt.strftime("%Y-%m-%d %H:%M:%S"),
        "LoginDateTime2": flagged["LoginDateTime2"].dt.strftime("%Y-%m-%d %H:%M:%S"),
        "State1": flagged["State1"],
        "State2": flagged["State2"],
        "Latitude1": flagged["Latitude1"].map(repr),
        "Longitude1": flagged["Longitude1"].map(repr),
        "Latitude2": flagged["Latitude2"].map(repr),
        "Longitude2": flagged["Longitude2"].map(repr),
        "LoginSuccess1": flagged["LoginSuccess1"],
        "LoginSuccess2": flagged["LoginSuccess2"],
        "DistanceMiles": flagged["DistanceMiles"].map(lambda v: f"{v:.2f}"),
        "HoursElapsed": flagged["HoursElapsed"].map(lambda v: f"{v:.4f}"),
        "ImpliedMPH": flagged["ImpliedMPH"].map(lambda v: "" if pd.isna(v) else f"{v:.2f}"),
        "SameDay": flagged["SameDay"],
    })
    path = write_csv(out, "distance_flags.csv")
    chart = travel_chart(pairs, flagged, "part6_distance_vs_time.png")

    per_user = (
        flagged.groupby("UserName")
        .agg(Pairs=("LogEntry1", "size"),
             SameDay=("SameDay", lambda s: int((s == "Yes").sum())),
             States=("State1", lambda s: ", ".join(sorted(
                 set(s) | set(flagged.loc[s.index, "State2"])))),
             MinMPH=("ImpliedMPH", "min"), MaxMPH=("ImpliedMPH", "max"))
        .reset_index()
        .sort_values(["Pairs", "UserName"], ascending=[False, True], kind="mergesort")
    )
    per_user_table = pd.DataFrame({
        "UserName": per_user["UserName"],
        "Flagged pairs": per_user["Pairs"],
        "Same-day": per_user["SameDay"],
        "States": per_user["States"],
        "Implied mph (min–max)": [f"{a:,.2f}–{b:,.2f}" for a, b in
                                   zip(per_user["MinMPH"], per_user["MaxMPH"])],
    })
    n_same = int((flagged["SameDay"] == "Yes").sum())
    lines = [
        f"**Threshold:** implied speed > {mph} mph and distance > {min_miles} miles. "
        f"**Reason:** {TRAVEL_REASON}",
        "",
        f"Method: {TRAVEL_COUNTRY} logins only, all attempts (successful and "
        "failed), filtered before pairing. Each user's logins are sorted by "
        "LoginDateTime (then LogEntry) and each login is paired with the user's "
        "next one. Distance uses the haversine formula with an Earth radius of "
        f"{EARTH_RADIUS_MILES:,} miles. Implied speed = miles ÷ hours elapsed; "
        "it is left blank when no time elapsed. A pair with no time elapsed but "
        f"more than {min_miles} miles apart is flagged as simultaneous logins at "
        "different places.",
        "",
        f"- {TRAVEL_COUNTRY} logins: {len(logins):,} by "
        f"{logins['UserName'].nunique():,} usernames",
        f"- Consecutive pairs: {len(pairs):,}",
        f"- Pairs with no time elapsed: {int(zero.sum()):,} (of which more than "
        f"{min_miles} miles apart: {int(simultaneous.sum()):,})",
        f"- Pairs with any distance > 0: {int((pairs['DistanceMiles'] > 0).sum()):,}",
        "",
        f"**Flagged pairs: {len(flagged):,}** (same-day: {n_same:,}), saved as "
        f"`{path.name}`.",
        "",
    ]
    lines += md_table(per_user_table) if len(per_user_table) else ["_None._"]
    lines += [
        "",
        f"![Distance vs. time between consecutive U.S. logins, flagged pairs "
        f"highlighted]({chart.relative_to(ROOT).as_posix()})",
        "",
        f"The {int(zero.sum()):,} pairs with no time elapsed cannot be drawn on "
        "the log-scale time axis; "
        + ("all of them are 0 miles apart." if (pairs.loc[zero, 'DistanceMiles'] == 0).all()
           else f"{int((pairs.loc[zero, 'DistanceMiles'] > 0).sum()):,} of them are more than 0 miles apart."),
    ]
    return lines


# Found during Part 7 exploration: a round-number coordinate in Kansas that
# 20,000+ login rows share. The users and IPs at it are found from the data.
DEFAULT_POINT = (38.0, -97.0)
EXCLUDE_FOR_BASELINE = ("Admin", "EJeanneau51")
PART6_THRESHOLDS = [(30, 0), (45, 0), (TRAVEL_MPH, TRAVEL_MIN_MILES), (150, 50)]
SAME_MOMENT_WINDOWS = [(0, "Same second"), (60, "Within 60 seconds"), (600, "Within 10 minutes")]


def default_point_rows(log, point=DEFAULT_POINT):
    """Boolean mask of rows at `point`, and the usernames with any such row."""
    at = (log["Latitude"] == point[0]) & (log["Longitude"] == point[1])
    return at, sorted(log.loc[at, "UserName"].unique())


def fail_rate(rows):
    return float((rows["LoginSuccess"] == "Failure").mean()) if len(rows) else float("nan")


def part7_group_users(log, at, group):
    """One row per user of the group: where and when they log in."""
    rows = []
    for u in group:
        mine = log["UserName"] == u
        d, real = log[mine & at], log[mine & ~at]
        days_d, days_r = set(d["Date"]), set(real["Date"])
        rows.append([u, len(d) + len(real), len(d), len(d) / (len(d) + len(real)),
                     len(days_d), len(days_r), len(days_d & days_r),
                     fail_rate(d), fail_rate(real)])
    t = pd.DataFrame(rows, columns=["UserName", "Attempts", "AtPoint", "Share", "DaysAtPoint",
                                    "DaysElsewhere", "DaysBoth", "FailAtPoint", "FailElsewhere"])
    if int(t["AtPoint"].sum()) != int(at.sum()):
        raise ValueError("Group rows at the default point do not add up to the total")
    t = t.sort_values(["AtPoint", "UserName"], ascending=[False, True], kind="mergesort")
    table = pd.DataFrame({
        "UserName": t["UserName"],
        "Attempts": t["Attempts"].map(lambda v: f"{v:,}"),
        "At point": t["AtPoint"].map(lambda v: f"{v:,}"),
        "Share at point": t["Share"].map(lambda v: f"{v * 100:.1f}%"),
        "Days at point": t["DaysAtPoint"],
        "Days elsewhere": t["DaysElsewhere"],
        "Days with both": t["DaysBoth"],
        "Failure rate at point": t["FailAtPoint"].map(lambda v: f"{v * 100:.1f}%"),
        "Failure rate elsewhere": t["FailElsewhere"].map(lambda v: f"{v * 100:.1f}%"),
    })
    return table, t


def part7_default_ips(log, at):
    """Every IP that maps to the default point, and whether it ever maps elsewhere."""
    ips = sorted(log.loc[at, "IPAddress"].unique())
    rows = log[log["IPAddress"].isin(ips)]
    g = rows.groupby("IPAddress").agg(
        Attempts=("LogEntry", "size"), Users=("UserName", "nunique"),
        Coordinates=("Latitude", lambda s: len(rows.loc[s.index, ["Latitude", "Longitude"]].drop_duplicates())),
        Elsewhere=("LogEntry", lambda s: int((~at[s.index]).sum())),
    ).reset_index().sort_values(["Attempts", "IPAddress"], ascending=[False, True], kind="mergesort")
    others = log[~log["IPAddress"].isin(ips)]
    per_ip = others.groupby("IPAddress")[["Latitude", "Longitude"]].apply(lambda x: len(x.drop_duplicates()))
    outside_users = sorted(set(rows["UserName"]) - set(log.loc[at, "UserName"]))
    table = g.assign(Attempts=g["Attempts"].map(lambda v: f"{v:,}"))
    table.columns = ["IPAddress", "Attempts", "Users", "Distinct coordinates", "Rows at another location"]
    return table, {
        "n_ips": len(ips), "n_elsewhere": int((g["Elsewhere"] > 0).sum()),
        "other_ips": len(per_ip), "other_one_coord": int((per_ip == 1).sum()),
        "outside_users": outside_users,
    }


def part7_label_mismatch(log, at, group):
    """The group's other coordinates: the State label on their rows vs. the
    label on other users' rows at the same coordinates."""
    in_group = log["UserName"].isin(group)
    real = log[in_group & ~at]
    rows = []
    for (ip, lat, lon), g in real.groupby(["IPAddress", "Latitude", "Longitude"], sort=True):
        same = log[(log["Latitude"] == lat) & (log["Longitude"] == lon) & ~in_group]
        lab = same["State"].value_counts().rename_axis("S").reset_index(name="n").sort_values(
            ["n", "S"], ascending=[False, True], kind="mergesort")
        rows.append([ip, f"{lat}, {lon}", ", ".join(sorted(set(g["State"]))), f"{len(g):,}",
                     lab["S"].iloc[0] if len(lab) else "", f"{int(lab['n'].iloc[0]):,}" if len(lab) else "0",
                     same["UserName"].nunique()])
    table = pd.DataFrame(rows, columns=[
        "IPAddress", "Coordinates", "Group's label", "Group's rows",
        "Other users' label", "Other users' rows", "Other users"])
    label_rows = log[log["State"].isin(set(log.loc[in_group, "State"]))]
    return table, {
        "labels": sorted(set(log.loc[in_group, "State"])),
        "label_rows": len(label_rows),
        "label_users": label_rows["UserName"].nunique(),
        "label_outside": sorted(set(label_rows["UserName"]) - set(group)),
    }


def part7_failure_rates(log, at, group):
    in_group = log["UserName"].isin(group)
    others = log[~in_group]
    rows = [
        ("The group at the default point", log[at]),
        ("The group at other coordinates", log[in_group & ~at]),
        ("Everyone else", others),
        (f"Everyone else, excluding {', '.join(EXCLUDE_FOR_BASELINE)}",
         others[~others["UserName"].isin(EXCLUDE_FOR_BASELINE)]),
    ]
    return pd.DataFrame(
        [[name, f"{len(r):,}", f"{fail_rate(r) * 100:.2f}%"] for name, r in rows],
        columns=["Group", "Attempts", "Failure rate"],
    )


def part7_part6_effect(log, point=DEFAULT_POINT):
    """Part 6 pairs at several thresholds, with and without the default point."""
    _, pairs = us_login_pairs(log)
    on_point = (
        ((pairs["Latitude1"] == point[0]) & (pairs["Longitude1"] == point[1]))
        | ((pairs["Latitude2"] == point[0]) & (pairs["Longitude2"] == point[1]))
    )
    moving = pairs["HoursElapsed"] > 0
    rows = []
    for mph, miles in PART6_THRESHOLDS:
        f = moving & (pairs["ImpliedMPH"] > mph) & (pairs["DistanceMiles"] > miles)
        label = f"> {mph} mph" + (f" and > {miles} miles" if miles else "")
        if (mph, miles) == (TRAVEL_MPH, TRAVEL_MIN_MILES):
            label += " (Part 6 rule)"
        rows.append({
            "Threshold": label, "Pairs": int(f.sum()), "OnPoint": int((f & on_point).sum()),
            "Users": pairs.loc[f, "UserName"].nunique(),
            "UsersLeft": pairs.loc[f & ~on_point, "UserName"].nunique(),
        })
    t = pd.DataFrame(rows)
    table = pd.DataFrame({
        "Threshold": t["Threshold"], "Pairs": t["Pairs"].map(lambda v: f"{v:,}"),
        "Involving the default point": t["OnPoint"].map(lambda v: f"{v:,}"),
        "Not involving it": (t["Pairs"] - t["OnPoint"]).map(lambda v: f"{v:,}"),
        "Users": t["Users"], "Users left without those pairs": t["UsersLeft"],
    })
    return table, t, int((pairs["DistanceMiles"] > 0).sum()), int((on_point & (pairs["DistanceMiles"] > 0)).sum())


def back_to_back_other_user(rows, seconds):
    """Pairs of consecutive attempts on the same IP (in time order) made by two
    different users within `seconds` of each other."""
    r = rows.sort_values(["IPAddress", "LoginDateTime", "LogEntry"], kind="mergesort").reset_index(drop=True)
    prev = r.shift(1)
    gap = (r["LoginDateTime"] - prev["LoginDateTime"]).dt.total_seconds()
    m = r["IPAddress"].eq(prev["IPAddress"]) & r["UserName"].ne(prev["UserName"]) & (gap <= seconds)
    return r[m], prev[m]


def part7_same_moment(log, at, group):
    """Two users of the group on the same default IP at (nearly) the same moment,
    compared with the group's own other IPs."""
    in_group = log["UserName"].isin(group)
    point_rows, other_rows = log[at], log[in_group & ~at]
    table_rows, same_second = [], None
    for seconds, label in SAME_MOMENT_WINDOWS:
        a, a_prev = back_to_back_other_user(point_rows, seconds)
        b, _ = back_to_back_other_user(other_rows, seconds)
        if seconds == 0:
            same_second = (a, a_prev)
        table_rows.append([
            label,
            f"{len(a):,}", a["IPAddress"].nunique(), a["Date"].nunique(),
            f"{len(a) / len(point_rows) * 1000:.1f}",
            f"{len(b):,}", f"{len(b) / len(other_rows) * 1000:.1f}" if len(other_rows) else "",
        ])
    table = pd.DataFrame(table_rows, columns=[
        "Window", "Default IPs: pairs", "IPs", "Days", "Per 1,000 attempts",
        "Group's other IPs: pairs", "Per 1,000 attempts (other IPs)"])

    a, a_prev = same_second
    examples = pd.DataFrame({
        "IPAddress": a["IPAddress"].to_numpy(),
        "LoginDateTime": a["LoginDateTime"].dt.strftime("%Y-%m-%d %H:%M:%S").to_numpy(),
        "First user": a_prev["UserName"].to_numpy(), "First outcome": a_prev["LoginSuccess"].to_numpy(),
        "Second user": a["UserName"].to_numpy(), "Second outcome": a["LoginSuccess"].to_numpy(),
    })
    minute = point_rows["LoginDateTime"].dt.floor("min")
    users_per_min = point_rows.groupby([point_rows["IPAddress"], minute])["UserName"].nunique()
    ips_per_second = point_rows.groupby(["UserName", "LoginDateTime"])["IPAddress"].nunique()
    mine = log[in_group]
    both = mine.groupby([mine["UserName"], mine["LoginDateTime"].dt.floor("min")]).apply(
        lambda g: at[g.index].nunique(), include_groups=False)
    facts = {
        "min_two_users": int((users_per_min >= 2).sum()), "ip_minutes": len(users_per_min),
        "max_users_min": int(users_per_min.max()),
        "user_two_ips_second": int((ips_per_second > 1).sum()),
        "user_both_minute": int((both > 1).sum()),
        "point_rows": len(point_rows), "other_rows": len(other_rows),
    }
    return table, examples, facts


def part7_effect_chart(t, name):
    """Stacked bars: Part 6 pairs at each threshold, split by whether they
    involve the default point."""
    labels = [lab.replace(" and ", "\nand ").replace(" (Part 6 rule)", "\n(Part 6 rule)")
              for lab in t["Threshold"]]
    x = list(range(len(t)))
    off = (t["Pairs"] - t["OnPoint"]).tolist()
    on = t["OnPoint"].tolist()
    fig, ax = plt.subplots(figsize=(8, 4.8))
    plt.rcParams["hatch.linewidth"] = 1.2
    ax.bar(x, off, 0.6, color=SERIES_COLOR, zorder=2, label="Not involving the default point")
    ax.bar(x, on, 0.6, bottom=off, color=CONTEXT_COLOR, hatch="///", edgecolor="white",
           linewidth=0, zorder=2, label=f"Involving {DEFAULT_POINT[0]}, {DEFAULT_POINT[1]}")
    top = max(t["Pairs"])
    for xi, a, b in zip(x, off, on):
        if a:
            ax.text(xi, a / 2, f"{a:,}", ha="center", va="center", color="white", fontsize=9, zorder=3)
        if b and b >= top * 0.08:
            ax.text(xi, a + b / 2, f"{b:,}", ha="center", va="center", color=TEXT_PRIMARY, fontsize=9,
                    zorder=3, bbox=dict(boxstyle="square,pad=0.15", facecolor=CONTEXT_COLOR, edgecolor="none"))
        elif b:  # segment too thin to hold its label: label it beside the bar
            ax.annotate(f"{b:,} involving the point", xy=(xi + 0.3, a + b / 2), xytext=(4, 0),
                        textcoords="offset points", ha="left", va="center", color=TEXT_SECONDARY,
                        fontsize=8, zorder=3)
        ax.annotate(f"{a + b:,} pairs", xy=(xi, a + b), xytext=(0, 3), textcoords="offset points",
                    ha="center", va="bottom", color=TEXT_PRIMARY, fontsize=9)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, top * 1.15)
    ax.set_title("Part 6 travel pairs at each threshold, with and without the default point",
                 loc="left", color=TEXT_PRIMARY, fontsize=12)
    ax.set_ylabel("Flagged pairs", color=TEXT_SECONDARY)
    ax.grid(axis="y", color=GRID_COLOR, linewidth=0.8, zorder=0)
    ax.tick_params(colors=TEXT_SECONDARY, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS_COLOR)
    ax.legend(loc="upper right", frameon=False, labelcolor=TEXT_SECONDARY, fontsize=9)
    fig.tight_layout()
    return save_chart(fig, name)


def part7_exploration(log, emp):
    """Part 7: a shared default location (DEFAULT_POINT) used by a closed group
    of users, and what it does to the Part 6 travel test."""
    at, group = default_point_rows(log)
    in_group = log["UserName"].isin(group)
    users_table, _ = part7_group_users(log, at, group)
    ip_table, ip_facts = part7_default_ips(log, at)
    label_table, label_facts = part7_label_mismatch(log, at, group)
    fail_table = part7_failure_rates(log, at, group)
    effect_table, effect, moved, moved_on_point = part7_part6_effect(log)
    moment_table, examples, mf = part7_same_moment(log, at, group)
    chart = part7_effect_chart(effect, "part7_default_point_effect.png")
    if ip_facts["n_elsewhere"]:
        raise ValueError("A default-point IP maps to another location; review Table 2")

    group_emp = emp[emp["UserName"].isin(group)]
    lat, lon = DEFAULT_POINT
    pt = log[at]
    switch = log[in_group & (log["Country"] == TRAVEL_COUNTRY)].sort_values(
        ["UserName", "LoginDateTime", "LogEntry"], kind="mergesort")
    flag = at[switch.index]
    prev_flag, prev_user, prev_date = flag.shift(1), switch["UserName"].shift(1), switch["Date"].shift(1)
    changes = (switch["UserName"] == prev_user) & (flag != prev_flag)
    same_day_changes = int((changes & (switch["Date"] == prev_date)).sum())

    lines = [
        "### A shared default location",
        "",
        f"{len(pt):,} login rows sit at exactly {lat}, {lon}, a round-number point in "
        f"Kansas. They come from {len(group):,} usernames ({len(group_emp):,} in the "
        f"employee file, {int(group_emp['EndDate'].isna().sum()):,} with a blank EndDate), "
        f"on {pt['Date'].nunique():,} dates from {pt['Date'].min():%Y-%m-%d} to "
        f"{pt['Date'].max():%Y-%m-%d}. The group is every username with at least one "
        "row at this point.",
        "",
        "**The group's users.** Days at point / elsewhere = dates with at least one "
        "attempt at / not at the point.",
        "",
    ]
    lines += md_table(users_table)
    lines += [
        "",
        f"- Switches between the point and other coordinates (consecutive U.S. logins "
        f"of the same user): {int(changes.sum()):,}; within the same day: {same_day_changes:,}",
        "",
        "**IP addresses at the point.**",
        "",
        f"- IPs that map to {lat}, {lon}: {ip_facts['n_ips']:,}; of these, ever at "
        f"another location: {ip_facts['n_elsewhere']:,}",
        f"- Users of these IPs outside the group: {len(ip_facts['outside_users']):,}",
        f"- All other IPs: {ip_facts['other_ips']:,}, of which map to exactly one "
        f"coordinate: {ip_facts['other_one_coord']:,}",
        "",
    ]
    lines += md_table(ip_table)
    lines += [
        "",
        "**State label vs. coordinates.** The group's rows at other coordinates, "
        "compared with other users' rows at the same coordinates (most common label).",
        "",
    ]
    lines += md_table(label_table)
    lines += [
        "",
        f"- State labels on the group's rows: {', '.join(label_facts['labels'])}. Rows in "
        f"the whole log with that label: {label_facts['label_rows']:,}, from "
        f"{label_facts['label_users']:,} usernames; outside the group: "
        f"{len(label_facts['label_outside']):,}",
        "",
        "**Failure rates.**",
        "",
    ]
    lines += md_table(fail_table)
    lines += [
        "",
        "**Effect on Part 6.** Same pairs and rules as Part 6 (U.S. logins, all "
        "attempts). A pair involves the point if either login is at it. "
        f"Pairs with any distance > 0: {moved:,}, of which involve the point: "
        f"{moved_on_point:,}.",
        "",
    ]
    lines += md_table(effect_table)
    lines += [
        "",
        f"![Part 6 travel pairs at each threshold, with and without the default "
        f"point]({chart.relative_to(ROOT).as_posix()})",
        "",
        "**Two users on the same IP at the same moment.** Each IP's attempts in time "
        "order; a pair is two consecutive attempts by different users of the group "
        "within the window. Compared with the group's own other IPs, scaled per "
        f"1,000 attempts ({mf['point_rows']:,} attempts at the point, "
        f"{mf['other_rows']:,} at other coordinates).",
        "",
    ]
    lines += md_table(moment_table)
    lines += [
        "",
        "Same-second pairs on a default IP:",
        "",
    ]
    lines += md_table(examples) if len(examples) else ["_None._"]
    lines += [
        "",
        f"- Default-IP minutes with 2 or more of the group's users: "
        f"{mf['min_two_users']:,} of {mf['ip_minutes']:,}; most users in one minute "
        f"on one IP: {mf['max_users_min']:,}",
        f"- Same user on 2 or more default IPs in the same second: {mf['user_two_ips_second']:,}",
        f"- Same user at the point and at other coordinates in the same minute: "
        f"{mf['user_both_minute']:,}",
    ]
    return lines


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
        2: part2_basics(log, emp),
        3: part3_employee_analysis(log, emp),
        4: part4_data_integrity(log, emp),
        5: part5_holidays_all(log, emp),
        6: part6_travel_distance(log, emp),
        7: part7_exploration(log, emp),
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
