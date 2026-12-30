# IFRS 9 Expected Credit Loss (ECL) SQL Pipeline

SQLite + Python credit-risk pipeline that classifies a simulated 600-loan portfolio (`retail_mortgage`, `sme_loan`, and `auto_lease`) into IFRS 9 Stages 1, 2, and 3, calculates probability-weighted Expected Credit Loss (`ECL = PD x LGD x EAD`) across Upside (`25%`), Base (`50%`), and Downside (`25%`) macro scenarios, exports Power BI-ready CSVs, and validates reconciliation automatically with Pytest and GitHub Actions.

## Portfolio Staging Summary (EUR, simulated loan tape)

| IFRS 9 Stage | Loans | Total EAD (EUR) | Weighted ECL (EUR) | Coverage Ratio |
| --- | ---: | ---: | ---: | ---: |
| Stage 1 (12-month ECL) | 462 | 59,044,566.34 | 546,187.25 | 0.93% |
| Stage 2 (Lifetime ECL, SICR) | 100 | 12,605,996.23 | 704,871.09 | 5.59% |
| Stage 3 (Defaulted, PD = 100%) | 38 | 5,425,456.21 | 1,432,517.02 | 26.40% |
| **Total Portfolio** | **600** | **77,076,018.78** | **2,683,575.36** | **3.48%** |

## Automated Validation (`tests/test_ecl_pipeline.py`)

- Loan count (`600/600`) and Exposure at Default (`EUR 77,076,018.78`) reconcile between raw and staged tables.
- Coverage ratio increases monotonically across stages (`0.93% < 5.59% < 26.40%`).
- Scenario ECL orders strictly from `upside` to `base` to `downside`.
- Invalid macro scenario weights (not summing to `1.0`) raise `ValueError`.

## Run Locally

```bash
pip install -r requirements.txt
pytest -v
python -m src.ecl_pipeline
```
