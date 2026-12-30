import json
from pathlib import Path
import pytest
from src.ecl_pipeline import run_pipeline

def load_inputs():
    base = Path(__file__).resolve().parent.parent
    cfg = json.loads((base / "config/assumptions.json").read_text(encoding="utf-8"))
    sql_text = (base / "sql/staging_and_ecl.sql").read_text(encoding="utf-8")
    return cfg, sql_text

def test_ead_reconciles():
    res = run_pipeline(*load_inputs())
    assert res["raw_count"] == 600
    assert res["staged_count"] == 600
    assert res["staged_ead_eur"] == pytest.approx(res["raw_ead_eur"], abs=0.01)

def test_stage_coverage_increases():
    by_stage = {r["ifrs9_stage"]: r["coverage_ratio_pct"] for r in run_pipeline(*load_inputs())["stage_summary"]}
    assert by_stage[1] < by_stage[2] < by_stage[3]

def test_scenario_ordering():
    by_sc = {r["scenario_name"]: r["scenario_ecl_eur"] for r in run_pipeline(*load_inputs())["scenario_summary"]}
    assert by_sc["upside"] < by_sc["base"] < by_sc["downside"]

def test_bad_weights_raise():
    cfg, sql_text = load_inputs()
    cfg["macro_scenarios"]["downside"]["weight"] = 0.50
    with pytest.raises(ValueError, match="weights"):
        run_pipeline(cfg, sql_text)
