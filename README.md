# Old Mirchi Restaurant Intelligence

Sales prediction and stock-aware production planning system built with Python, Streamlit, Pandas, NumPy, OpenPyXL, and Plotly.

## Modules

1. **Executive Dashboard** — Sales trends, weekday averages, category distribution, and top-selling menu items (INR formatted).
2. **Historical Sales** — Searchable and filterable transaction explorer by category and weekday.
3. **Sales Prediction** — Forecasts item-level demand for Thursday–Sunday using the latest five historical reports strictly before the target date, distinguishing missing reports (`—`) from genuine zero-sales (`0`), using historical item-level weighted average pricing.
4. **Data Validation** — Read-only import and schema/quality validation of the `Master_Sales_Data` worksheet.
5. **Production Planning** — Stock-aware planning supporting **Forecast Only** and **Stock Adjusted** modes, explicit confirmation status tracking (`Confirmed` vs `Unconfirmed`), manual overrides, kitchen preparation summary, and formatted Excel export.

## Data Privacy

- Original restaurant sales workbooks (`data/*.xlsx`) are excluded from version control via `.gitignore`.
- The application always reads workbooks strictly in **read-only mode** and never modifies the source file.
- Production stock entries and manual approvals are currently session-based (Streamlit session state).

## Setup & Run

```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Place `OLD_MIRCHI_MASTER_SALES_DATA.xlsx` inside the `data/` folder, or upload it through the sidebar **Data Source** section.

## Running Tests

```powershell
python -m unittest tests/test_predictor.py tests/test_production_planner.py -v
```
