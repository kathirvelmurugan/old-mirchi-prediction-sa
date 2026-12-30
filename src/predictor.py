"""Sales prediction engine for Old Mirchi (Phase 2).

This module has no Streamlit dependency so prediction logic can be tested
independently from the UI. It operates strictly on copies of the validated
DataFrame and never modifies any file on disk.

Pricing Methodology
-------------------
For each ``Item Code``, the historical unit selling price is computed as the
quantity-weighted average selling price:

    Unit Price = Total Sales Value / Total Qty

1. Primary window: records for that ``Item Code`` across the selected latest
   ``lookback_count`` (default 5) historical reports for the target weekday,
   strictly before ``target_date``. Only records with ``Qty > 0`` are used in
   the denominator.
2. Fallback window: if the item has no positive-quantity sales in the 5-report
   window (for example, all recorded observations in the window are zero-sales
   entries), the engine falls back to all historical records for that
   ``Item Code`` strictly before ``target_date`` where ``Qty > 0``.
3. If no positive-quantity sales exist prior to ``target_date``, the unit price
   is ``None`` (treated as ``0.0`` when summing portfolio predicted value, and
   explicitly flagged with ``Price Source = "No Price Data"``).

Missing Reports vs. Zero-Sales Records
--------------------------------------
- A **missing report** means the ``Item Code`` did not appear in a given
  historical report date at all. In the historical matrix, it is stored as
  ``NaN`` (not ``0``) and excluded from ``Average Qty``.
- A **zero-sales record** means the ``Item Code`` explicitly appeared in that
  historical report with ``Qty == 0``. It is stored as ``0`` and included in
  ``Average Qty``.

Portion Rounding
----------------
``Predicted Qty`` is rounded to whole portions using standard round-half-up
(``ROUND_HALF_UP``) so half portions always round up for kitchen planning.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

import numpy as np
import pandas as pd

from src.config import (
    DEFAULT_DEMAND_TOP_N,
    LOOKBACK_REPORT_COUNT,
    PREDICTION_WEEKDAYS,
    WEEKDAY_ABBR_MAP,
)

WEEKDAY_NAME_TO_INDEX: dict[str, int] = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}

PRICING_METHODOLOGY_DOC = """
**Historical Item-Level Weighted Average Selling Price**

1. **Primary Pricing Window (Selected Historical Reports):**
   For each `Item Code`, `Unit Price = Sum(Sales Value) / Sum(Qty)` across the
   selected historical weekday reports (up to the latest 5 reports strictly
   before the target date), considering records with `Qty > 0`.
2. **Fallback Pricing Window (All Prior Dates):**
   If an item has no positive-quantity sales in those 5 reports, the engine
   uses `Sum(Sales Value) / Sum(Qty)` across all historical dates strictly
   before the target date.
3. **Unpriced Items:**
   If no positive-quantity sales exist prior to the target date, `Unit Price`
   is left blank and flagged as `No Price Data`.
4. **Predicted Sales Value:**
   `Predicted Sales Value = Predicted Qty (whole portions) × Unit Price`.
5. **Missing vs. Zero-Sales:**
   Absent item rows in a daily report are treated as **Missing** (`NaN`) and
   excluded from `Average Qty`. Explicit `Qty = 0` rows are treated as genuine
   **Zero-Sales** and included in `Average Qty`.
""".strip()


@dataclass(frozen=True)
class PredictionResult:
    """Structured output returned by :func:`generate_sales_prediction`."""

    weekday: str
    target_date: date
    lookback_count: int
    selected_dates: tuple[date, ...]
    predictions_df: pd.DataFrame
    daily_history_df: pd.DataFrame
    high_demand_df: pd.DataFrame
    low_demand_df: pd.DataFrame
    category_summary_df: pd.DataFrame
    total_predicted_qty: int
    total_predicted_sales: float
    total_items: int
    items_with_missing_reports: int
    items_with_zero_sales: int
    warnings: tuple[str, ...]


def _normalize_weekday_label(value: object) -> str | None:
    """Normalize a weekday string to lowercase full name."""
    if value is None or pd.isna(value):
        return None
    text = str(value).strip().lower()
    if text in WEEKDAY_NAME_TO_INDEX:
        return text
    return WEEKDAY_ABBR_MAP.get(text)


def round_half_up(value: float) -> int:
    """Round a numeric quantity to the nearest whole portion (half rounds up)."""
    if pd.isna(value):
        return 0
    return int(Decimal(str(float(value))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def suggest_next_target_date(df: pd.DataFrame, weekday: str) -> date:
    """Return the first date matching ``weekday`` strictly after the latest data date."""
    target_idx = WEEKDAY_NAME_TO_INDEX[weekday.strip().lower()]
    if "Date" in df.columns and df["Date"].notna().any():
        max_date = pd.to_datetime(df["Date"], errors="coerce").dropna().max().date()
    else:
        max_date = date.today()

    days_ahead = (target_idx - max_date.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return max_date + timedelta(days=days_ahead)


def get_historical_weekday_dates(
    df: pd.DataFrame,
    weekday: str,
    target_date: date,
    lookback_count: int = LOOKBACK_REPORT_COUNT,
) -> list[date]:
    """Return up to ``lookback_count`` latest dates for ``weekday`` strictly before ``target_date``.

    Dates are returned in chronological order (oldest to newest).
    """
    normalized_target = weekday.strip().lower()
    if normalized_target not in WEEKDAY_NAME_TO_INDEX:
        raise ValueError(f"Unsupported weekday: '{weekday}'.")

    working = df.copy()
    working["_date"] = pd.to_datetime(working["Date"], errors="coerce").dt.date
    working["_weekday"] = working["Weekday"].map(_normalize_weekday_label)

    mask = (
        (working["_weekday"] == normalized_target)
        & working["_date"].notna()
        & (working["_date"] < target_date)
    )
    unique_dates = sorted(working.loc[mask, "_date"].unique().tolist())
    return unique_dates[-lookback_count:]


def _prepare_working_df(df: pd.DataFrame) -> pd.DataFrame:
    """Return a clean working copy with typed columns needed for prediction."""
    required = {"Date", "Weekday", "Item Code", "Item Name", "Category", "Qty", "Sales Value"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(
            f"Cannot run prediction; missing required column(s): {', '.join(missing)}."
        )

    working = df.copy()
    working["_date"] = pd.to_datetime(working["Date"], errors="coerce").dt.date
    working["_weekday"] = working["Weekday"].map(_normalize_weekday_label)
    working["Item Code"] = working["Item Code"].astype("string").str.strip()
    working["Item Name"] = working["Item Name"].astype("string").str.strip()
    working["Category"] = working["Category"].astype("string").str.strip()
    working["Qty"] = pd.to_numeric(working["Qty"], errors="coerce")
    working["Sales Value"] = pd.to_numeric(working["Sales Value"], errors="coerce")

    valid_mask = (
        working["_date"].notna()
        & working["Item Code"].notna()
        & working["Item Code"].ne("")
        & working["Qty"].notna()
    )
    return working.loc[valid_mask].copy()


def _compute_weighted_prices(records: pd.DataFrame) -> dict[str, float]:
    """Compute quantity-weighted average unit selling price per Item Code."""
    positive = records[(records["Qty"] > 0) & records["Sales Value"].notna()].copy()
    if positive.empty:
        return {}

    grouped = positive.groupby("Item Code", as_index=True).agg(
        total_sales=("Sales Value", "sum"),
        total_qty=("Qty", "sum"),
    )
    grouped = grouped[grouped["total_qty"] > 0]
    return (grouped["total_sales"] / grouped["total_qty"]).to_dict()


def _classify_report_status(missing_count: int, zero_count: int) -> str:
    """Return a human-readable data-completeness label for an item."""
    if missing_count == 0 and zero_count == 0:
        return "Complete"
    if missing_count > 0 and zero_count > 0:
        return "Missing & Zero-Sales"
    if missing_count > 0:
        return "Missing Reports"
    return "Zero-Sales Recorded"


def generate_sales_prediction(
    df: pd.DataFrame,
    weekday: str,
    target_date: date,
    lookback_count: int = LOOKBACK_REPORT_COUNT,
    top_n: int = DEFAULT_DEMAND_TOP_N,
) -> PredictionResult:
    """Generate item-level sales predictions for a target weekday and date.

    Parameters
    ----------
    df:
        Validated sales DataFrame from ``Master_Sales_Data``.
    weekday:
        One of ``Thursday``, ``Friday``, ``Saturday``, or ``Sunday``.
    target_date:
        Prediction date. Only historical reports strictly before this date
        are included.
    lookback_count:
        Number of latest historical reports to retrieve (default: 5).
    top_n:
        Number of items to include in high-demand and low-demand rankings.
    """
    if weekday not in PREDICTION_WEEKDAYS:
        raise ValueError(
            f"Invalid prediction weekday '{weekday}'. "
            f"Choose one of: {', '.join(PREDICTION_WEEKDAYS)}."
        )
    if lookback_count < 1:
        raise ValueError("lookback_count must be at least 1.")

    working = _prepare_working_df(df)
    warnings: list[str] = []

    expected_weekday_idx = WEEKDAY_NAME_TO_INDEX[weekday.lower()]
    if target_date.weekday() != expected_weekday_idx:
        actual_name = target_date.strftime("%A")
        warnings.append(
            f"Target date {target_date.isoformat()} falls on a {actual_name}, "
            f"not {weekday}. Historical lookup still uses {weekday} reports "
            f"strictly before {target_date.isoformat()}."
        )

    selected_dates = get_historical_weekday_dates(
        working,
        weekday=weekday,
        target_date=target_date,
        lookback_count=lookback_count,
    )

    if len(selected_dates) == 0:
        raise ValueError(
            f"No historical {weekday} reports found strictly before "
            f"{target_date.isoformat()}."
        )

    if len(selected_dates) < lookback_count:
        warnings.append(
            f"Only {len(selected_dates)} historical {weekday} report(s) were "
            f"available strictly before {target_date.isoformat()} "
            f"(requested {lookback_count}). Averages use available reports only."
        )

    date_labels = [d.isoformat() for d in selected_dates]
    window_df = working[working["_date"].isin(selected_dates)].copy()
    all_prior_df = working[working["_date"] < target_date].copy()

    # Check if any duplicate (Date, Item Code) rows exist in the window and aggregate safely
    if window_df.duplicated(subset=["_date", "Item Code"]).any():
        warnings.append(
            "Multiple rows for the same (Date, Item Code) were found in the "
            "selected historical window and summed per date."
        )

    # Latest known Item Name and Category per Item Code (matched strictly by Item Code)
    latest_meta = (
        window_df.sort_values("_date")
        .groupby("Item Code", as_index=False)
        .agg(
            **{
                "Item Name": ("Item Name", "last"),
                "Category": ("Category", "last"),
            }
        )
    )

    # Aggregate Qty per (Item Code, Date) so absent dates remain NaN (missing), NOT 0
    qty_by_item_date = (
        window_df.groupby(["Item Code", "_date"], as_index=False)["Qty"]
        .sum()
    )
    qty_pivot = qty_by_item_date.pivot(
        index="Item Code",
        columns="_date",
        values="Qty",
    )
    # Ensure all selected historical dates appear as columns in chronological order
    qty_pivot = qty_pivot.reindex(columns=selected_dates)
    qty_pivot.columns = date_labels

    # Pricing: primary window weighted average, fallback to all prior dates
    window_prices = _compute_weighted_prices(window_df)
    prior_prices = _compute_weighted_prices(all_prior_df)

    num_reports = len(selected_dates)
    rows: list[dict[str, object]] = []

    meta_lookup = latest_meta.set_index("Item Code")
    for item_code in qty_pivot.index:
        item_name = meta_lookup.loc[item_code, "Item Name"]
        category = meta_lookup.loc[item_code, "Category"]

        qty_values = qty_pivot.loc[item_code]
        reported_values = qty_values.dropna()
        reports_present = int(len(reported_values))
        missing_count = num_reports - reports_present
        zero_sales_count = int((reported_values == 0).sum())

        # Average strictly over reported observations (distinguishing missing from zero)
        avg_qty = float(reported_values.mean()) if reports_present > 0 else 0.0
        predicted_qty = round_half_up(avg_qty)

        if item_code in window_prices:
            unit_price: float | None = float(window_prices[item_code])
            price_source = f"{num_reports}-Report Window"
        elif item_code in prior_prices:
            unit_price = float(prior_prices[item_code])
            price_source = "All Prior Dates"
        else:
            unit_price = None
            price_source = "No Price Data"

        predicted_sales = (
            float(predicted_qty * unit_price) if unit_price is not None else 0.0
        )

        row: dict[str, object] = {
            "Item Code": str(item_code),
            "Item Name": "" if pd.isna(item_name) else str(item_name),
            "Category": "" if pd.isna(category) else str(category),
        }
        for label in date_labels:
            val = qty_values[label]
            row[label] = np.nan if pd.isna(val) else float(val)

        row["Reports Present"] = f"{reports_present}/{num_reports}"
        row["Missing Reports"] = missing_count
        row["Zero-Sales Count"] = zero_sales_count
        row["Data Status"] = _classify_report_status(missing_count, zero_sales_count)
        row["Average Qty"] = round(avg_qty, 2)
        row["Predicted Qty"] = predicted_qty
        row["Unit Price"] = round(unit_price, 2) if unit_price is not None else np.nan
        row["Price Source"] = price_source
        row["Predicted Sales Value"] = round(predicted_sales, 2)
        rows.append(row)

    predictions_df = pd.DataFrame(rows).sort_values(
        by=["Predicted Qty", "Predicted Sales Value", "Item Code"],
        ascending=[False, False, True],
    ).reset_index(drop=True)

    # Historical daily totals across the selected report dates
    daily_totals = (
        window_df.groupby("_date", as_index=False)
        .agg(
            Total_Qty=("Qty", "sum"),
            Total_Sales_Value=("Sales Value", "sum"),
            Items_Reported=("Item Code", "nunique"),
        )
        .sort_values("_date")
    )
    daily_history_df = pd.DataFrame(
        {
            "Date": [d.isoformat() for d in daily_totals["_date"]],
            "Total Qty": daily_totals["Total_Qty"].astype(float),
            "Total Sales Value": daily_totals["Total_Sales_Value"].round(2),
            "Items Reported": daily_totals["Items_Reported"].astype(int),
        }
    )

    # High-demand and low-demand rankings
    effective_n = max(1, min(top_n, len(predictions_df)))
    demand_cols = [
        "Item Code",
        "Item Name",
        "Category",
        "Reports Present",
        "Average Qty",
        "Predicted Qty",
        "Predicted Sales Value",
        "Data Status",
    ]
    high_demand_df = (
        predictions_df.sort_values(
            by=["Predicted Qty", "Average Qty", "Item Code"],
            ascending=[False, False, True],
        )
        .head(effective_n)[demand_cols]
        .reset_index(drop=True)
    )
    low_demand_df = (
        predictions_df.sort_values(
            by=["Predicted Qty", "Average Qty", "Item Code"],
            ascending=[True, True, True],
        )
        .head(effective_n)[demand_cols]
        .reset_index(drop=True)
    )

    # Category summary
    category_summary_df = (
        predictions_df.groupby("Category", as_index=False)
        .agg(
            Items=("Item Code", "nunique"),
            Predicted_Qty=("Predicted Qty", "sum"),
            Predicted_Sales_Value=("Predicted Sales Value", "sum"),
        )
        .rename(
            columns={
                "Predicted_Qty": "Predicted Qty",
                "Predicted_Sales_Value": "Predicted Sales Value",
            }
        )
        .sort_values("Predicted Sales Value", ascending=False)
        .reset_index(drop=True)
    )
    category_summary_df["Predicted Sales Value"] = (
        category_summary_df["Predicted Sales Value"].round(2)
    )

    total_predicted_qty = int(predictions_df["Predicted Qty"].sum())
    total_predicted_sales = round(float(predictions_df["Predicted Sales Value"].sum()), 2)
    items_with_missing = int((predictions_df["Missing Reports"] > 0).sum())
    items_with_zero = int((predictions_df["Zero-Sales Count"] > 0).sum())

    return PredictionResult(
        weekday=weekday,
        target_date=target_date,
        lookback_count=lookback_count,
        selected_dates=tuple(selected_dates),
        predictions_df=predictions_df,
        daily_history_df=daily_history_df,
        high_demand_df=high_demand_df,
        low_demand_df=low_demand_df,
        category_summary_df=category_summary_df,
        total_predicted_qty=total_predicted_qty,
        total_predicted_sales=total_predicted_sales,
        total_items=int(len(predictions_df)),
        items_with_missing_reports=items_with_missing,
        items_with_zero_sales=items_with_zero,
        warnings=tuple(warnings),
    )
