import csv
import json
import random
import sqlite3
from pathlib import Path

def generate_loan_tape(cfg):
    rng = random.Random(int(cfg["seed"]))
    segs = {
        "retail_mortgage": (80000.0, 380000.0, 0.004, 0.025, 0.18),
        "sme_loan": (25000.0, 220000.0, 0.012, 0.060, 0.42),
        "auto_lease": (12000.0, 55000.0, 0.008, 0.045, 0.32),
    }
    rows = []
    idx = 1
    for seg, (lo, hi, plo, phi, base_lgd) in segs.items():
        for _ in range(int(cfg["loans_per_segment"])):
            ead = round(rng.uniform(lo, hi), 2)
            orig_pd = round(rng.uniform(plo, phi), 5)
            roll = rng.random()
            if roll < 0.78:
                dpd = rng.randint(0, 14)
                curr_pd = round(min(0.95, orig_pd * rng.uniform(0.75, 1.45)), 5)
            elif roll < 0.94:
                dpd = rng.randint(15, 65)
                curr_pd = round(min(0.95, orig_pd * rng.uniform(2.05, 3.80)), 5)
            else:
                dpd = rng.randint(90, 180)
                curr_pd = round(min(0.99, orig_pd * rng.uniform(4.00, 7.00)), 5)
            life_pd = round(min(0.99, 1.0 - (1.0 - curr_pd) ** 3), 5)
            lgd = round(min(0.95, max(0.05, base_lgd + rng.uniform(-0.05, 0.06))), 4)
            rows.append({
                "loan_id": f"LN-{idx:05d}",
                "reporting_date": cfg["reporting_date"],
                "segment": seg,
                "ead_eur": ead,
                "origination_pd_12m": orig_pd,
                "current_pd_12m": curr_pd,
                "lifetime_pd": life_pd,
                "lgd": lgd,
                "days_past_due": dpd,
            })
            idx += 1
    return rows

def run_pipeline(cfg, sql_text, loans=None):
    scenarios = cfg["macro_scenarios"]
    if abs(sum(float(v["weight"]) for v in scenarios.values()) - 1.0) > 1e-6:
        raise ValueError("Macro scenario weights must sum to 1.0.")
    tape = generate_loan_tape(cfg) if loans is None else loans
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    try:
        con.execute("CREATE TABLE raw_loans (loan_id TEXT PRIMARY KEY, reporting_date TEXT, segment TEXT, ead_eur REAL, origination_pd_12m REAL, current_pd_12m REAL, lifetime_pd REAL, lgd REAL, days_past_due INTEGER)")
        con.executemany("INSERT INTO raw_loans VALUES (:loan_id,:reporting_date,:segment,:ead_eur,:origination_pd_12m,:current_pd_12m,:lifetime_pd,:lgd,:days_past_due)", tape)
        con.execute("CREATE TABLE macro_scenarios (scenario_name TEXT PRIMARY KEY, scenario_weight REAL, pd_multiplier REAL, lgd_multiplier REAL)")
        con.executemany("INSERT INTO macro_scenarios VALUES (?,?,?,?)", [(k, v["weight"], v["pd_multiplier"], v["lgd_multiplier"]) for k, v in scenarios.items()])
        bound_sql = (
            sql_text
            .replace(":default_dpd_threshold", str(cfg["default_dpd_threshold"]))
            .replace(":sicr_dpd_threshold", str(cfg["sicr_dpd_threshold"]))
            .replace(":sicr_pd_ratio_threshold", str(cfg["sicr_pd_ratio_threshold"]))
        )
        con.executescript(bound_sql)
        raw = con.execute("SELECT COUNT(*) AS cnt, ROUND(SUM(ead_eur), 2) AS ead FROM raw_loans").fetchone()
        stg = con.execute("SELECT COUNT(*) AS cnt, ROUND(SUM(ead_eur), 2) AS ead FROM loan_weighted_ecl").fetchone()
        by_stage = [dict(r) for r in con.execute("SELECT ifrs9_stage, COUNT(*) AS loan_count, ROUND(SUM(ead_eur), 2) AS total_ead_eur, ROUND(SUM(weighted_ecl_eur), 2) AS weighted_ecl_eur, ROUND(100.0 * SUM(weighted_ecl_eur) / SUM(ead_eur), 4) AS coverage_ratio_pct FROM loan_weighted_ecl GROUP BY ifrs9_stage ORDER BY ifrs9_stage")]
        by_seg = [dict(r) for r in con.execute("SELECT segment, ifrs9_stage, COUNT(*) AS loan_count, ROUND(SUM(ead_eur), 2) AS total_ead_eur, ROUND(SUM(weighted_ecl_eur), 2) AS weighted_ecl_eur, ROUND(100.0 * SUM(weighted_ecl_eur) / SUM(ead_eur), 4) AS coverage_ratio_pct FROM loan_weighted_ecl GROUP BY segment, ifrs9_stage ORDER BY segment, ifrs9_stage")]
        by_sc = [dict(r) for r in con.execute("SELECT scenario_name, MAX(scenario_weight) AS scenario_weight, ROUND(SUM(ead_eur), 2) AS total_ead_eur, ROUND(SUM(scenario_ecl_eur), 2) AS scenario_ecl_eur FROM scenario_ecl GROUP BY scenario_name ORDER BY scenario_ecl_eur")]
    finally:
        con.close()
    tot_ecl = round(sum(float(r["weighted_ecl_eur"]) for r in by_stage), 2)
    return {
        "raw_count": raw["cnt"],
        "staged_count": stg["cnt"],
        "raw_ead_eur": raw["ead"],
        "staged_ead_eur": stg["ead"],
        "total_weighted_ecl_eur": tot_ecl,
        "portfolio_coverage_pct": round(100.0 * tot_ecl / float(stg["ead"]), 4),
        "stage_summary": by_stage,
        "segment_summary": by_seg,
        "scenario_summary": by_sc,
    }

def main():
    base = Path(__file__).resolve().parent.parent if "__file__" in globals() else Path("ifrs9-ecl-data-pipeline")
    cfg = json.loads((base / "config/assumptions.json").read_text(encoding="utf-8"))
    sql_text = (base / "sql/staging_and_ecl.sql").read_text(encoding="utf-8")
    res = run_pipeline(cfg, sql_text)
    out_dir = base / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in [
        ("ecl_stage_summary.csv", res["stage_summary"]),
        ("ecl_segment_summary.csv", res["segment_summary"]),
        ("ecl_scenario_summary.csv", res["scenario_summary"]),
    ]:
        with (out_dir / name).open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    print(f"Loans: {res['staged_count']}/{res['raw_count']} | EAD: EUR {res['staged_ead_eur']:,.2f}")
    print(f"Weighted ECL: EUR {res['total_weighted_ecl_eur']:,.2f} ({res['portfolio_coverage_pct']:.2f}% coverage)")
    for row in res["stage_summary"]:
        print(f"  Stage {row['ifrs9_stage']}: {row['loan_count']} loans | EAD EUR {row['total_ead_eur']:,.2f} | ECL EUR {row['weighted_ecl_eur']:,.2f} ({row['coverage_ratio_pct']:.2f}%)")

if __name__ == "__main__":
    main()
