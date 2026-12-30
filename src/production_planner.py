"""Stock-aware production planning engine for Old Mirchi (Phase 3).

Pure Python / Pandas / OpenPyXL module with zero Streamlit dependency so all
calculations, validations, status classifications, and Excel exports can be
tested independently from the UI.

Important Guarantees
--------------------
- Consumes ``predictions_df`` produced by :func:`src.predictor.generate_sales_prediction`.
  Does NOT duplicate or modify any sales prediction formulas.
- Never modifies the original sales Excel workbook.
- Distinguishes **unentered stock** (``Stock Not Entered``) from **confirmed
  zero stock** (``No Stock``). Unentered stock defaults to ``0`` numerically so
  downstream totals remain well-defined while preserving explicit status.
- Enforces non-negative whole numbers for all stock and production quantities.

Calculation Rules
-----------------
- **Forecast Only:**
  ``Additional Production Required = Predicted Qty``
  ``Recommended Production Qty = Predicted Qty``
- **Stock Adjusted:**
  ``Additional Production Required = max(0, Predicted Qty - Existing Usable Prepared Stock)``
  ``Recommended Production Qty = max(0, Predicted Qty - Existing Usable Prepared Stock)``
- **Manual Override:**
  ``Final Approved Production Qty`` defaults to ``Recommended Production Qty``
  and may be overridden independently by the manager.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from io import BytesIO
from typing import Mapping

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
import pandas as pd

MODE_FORECAST_ONLY = "Forecast Only"
MODE_STOCK_ADJUSTED = "Stock Adjusted"
PRODUCTION_MODES: tuple[str, ...] = (MODE_FORECAST_ONLY, MODE_STOCK_ADJUSTED)

STOCK_STATUS_NOT_ENTERED = "Stock Not Entered"
STOCK_STATUS_NO_STOCK = "No Stock"
STOCK_STATUS_PARTIAL = "Partial Stock"
STOCK_STATUS_SUFFICIENT = "Sufficient Stock"
STOCK_STATUS_EXCESS = "Excess Stock"

ALL_STOCK_STATUSES: tuple[str, ...] = (
    STOCK_STATUS_NOT_ENTERED,
    STOCK_STATUS_NO_STOCK,
    STOCK_STATUS_PARTIAL,
    STOCK_STATUS_SUFFICIENT,
    STOCK_STATUS_EXCESS,
)


@dataclass(frozen=True)
class ProductionPlanResult:
    """Structured output returned by :func:`build_production_plan`."""

    mode: str
    weekday: str
    target_date: date | None
    plan_df: pd.DataFrame
    summary_df: pd.DataFrame
    total_items: int
    confirmed_stock_items: int
    unconfirmed_stock_items: int
    stock_confirmation_pct: float
    is_stock_fully_confirmed: bool
    total_predicted_demand: int
    total_existing_stock: int
    total_confirmed_existing_stock: int
    total_additional_required: int
    total_recommended_production: int
    total_final_approved: int
    stock_status_counts: dict[str, int]
    overridden_item_count: int


def normalize_non_negative_int(value: object, field_name: str = "Quantity") -> int:
    """Validate that ``value`` is a non-negative whole number and return ``int``.

    Raises ``ValueError`` for negative numbers, NaN/None, non-numeric inputs,
    or fractional values that are not whole integers.
    """
    if value is None or pd.isna(value):
        raise ValueError(f"{field_name} must be a non-negative whole number.")

    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a numeric whole number, not boolean.")

    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{field_name} must be a valid non-negative whole number (got {value!r})."
        ) from exc

    if pd.isna(numeric):
        raise ValueError(f"{field_name} must be a non-negative whole number.")

    if numeric < 0:
        raise ValueError(
            f"{field_name} cannot be negative (got {value!r})."
        )

    if not numeric.is_integer():
        raise ValueError(
            f"{field_name} must be a whole number (got {value!r})."
        )

    return int(numeric)


def classify_stock_status(
    predicted_qty: int,
    stock_qty: int,
    stock_entered: bool,
) -> str:
    """Return the stock status label distinguishing unentered vs. confirmed zero."""
    if not stock_entered:
        return STOCK_STATUS_NOT_ENTERED
    if stock_qty == 0:
        return STOCK_STATUS_NO_STOCK
    if stock_qty < predicted_qty:
        return STOCK_STATUS_PARTIAL
    if stock_qty == predicted_qty:
        return STOCK_STATUS_SUFFICIENT
    return STOCK_STATUS_EXCESS


def build_production_plan(
    predictions_df: pd.DataFrame,
    mode: str = MODE_STOCK_ADJUSTED,
    stock_entries: Mapping[str, int | None] | None = None,
    approved_overrides: Mapping[str, int] | None = None,
    target_date: date | None = None,
    weekday: str = "",
) -> ProductionPlanResult:
    """Build a stock-aware production plan from existing prediction output.

    Parameters
    ----------
    predictions_df:
        DataFrame returned as ``PredictionResult.predictions_df``. Must contain
        ``Item Code``, ``Item Name``, ``Category``, and ``Predicted Qty``.
    mode:
        Either ``"Forecast Only"`` or ``"Stock Adjusted"``.
    stock_entries:
        Optional mapping of ``Item Code -> int | None``. A missing key or
        ``None`` means the manager has NOT yet entered stock for that item
        (status ``Stock Not Entered``, effective numeric stock ``0``). An
        explicit ``0`` means confirmed zero stock (status ``No Stock``).
    approved_overrides:
        Optional mapping of ``Item Code -> int`` representing manual manager
        overrides to ``Final Approved Production Qty``.
    target_date:
        Target production date (used for metadata and Excel export).
    weekday:
        Target weekday label (used for metadata and Excel export).
    """
    if mode not in PRODUCTION_MODES:
        raise ValueError(
            f"Invalid production mode '{mode}'. "
            f"Choose one of: {', '.join(PRODUCTION_MODES)}."
        )

    required_cols = {"Item Code", "Item Name", "Category", "Predicted Qty"}
    missing = sorted(required_cols - set(predictions_df.columns))
    if missing:
        raise ValueError(
            f"Cannot build production plan; missing column(s): {', '.join(missing)}."
        )

    stock_map = stock_entries or {}
    override_map = approved_overrides or {}

    plan_rows: list[dict[str, object]] = []
    status_counts: dict[str, int] = {status: 0 for status in ALL_STOCK_STATUSES}
    overridden_count = 0

    for _, src_row in predictions_df.iterrows():
        item_code = str(src_row["Item Code"]).strip()
        item_name = "" if pd.isna(src_row["Item Name"]) else str(src_row["Item Name"]).strip()
        category = "" if pd.isna(src_row["Category"]) else str(src_row["Category"]).strip()
        predicted_qty = normalize_non_negative_int(
            src_row["Predicted Qty"],
            field_name=f"Predicted Qty for {item_code}",
        )

        raw_stock = stock_map.get(item_code, None)
        if raw_stock is None or (isinstance(raw_stock, float) and pd.isna(raw_stock)):
            stock_entered = False
            existing_stock = 0
        else:
            stock_entered = True
            existing_stock = normalize_non_negative_int(
                raw_stock,
                field_name=f"Existing Usable Prepared Stock for {item_code}",
            )

        status = classify_stock_status(predicted_qty, existing_stock, stock_entered)
        status_counts[status] += 1

        confirmation_status = "Confirmed" if stock_entered else "Unconfirmed"

        if mode == MODE_FORECAST_ONLY:
            additional_required = predicted_qty
            recommendation_basis = "Forecast Only"
        else:
            additional_required = max(0, predicted_qty - existing_stock)
            recommendation_basis = (
                "Verified (Confirmed Stock)"
                if stock_entered
                else "Provisional (Unconfirmed Stock)"
            )

        recommended_qty = additional_required

        if item_code in override_map and override_map[item_code] is not None:
            final_approved = normalize_non_negative_int(
                override_map[item_code],
                field_name=f"Final Approved Production Qty for {item_code}",
            )
            if final_approved != recommended_qty:
                overridden_count += 1
        else:
            final_approved = recommended_qty

        plan_rows.append(
            {
                "Item Code": item_code,
                "Item Name": item_name,
                "Category": category,
                "Predicted Qty": predicted_qty,
                "Stock Entered": stock_entered,
                "Stock Confirmation Status": confirmation_status,
                "Existing Usable Prepared Stock": existing_stock,
                "Stock Status": status,
                "Recommendation Basis": recommendation_basis,
                "Additional Production Required": additional_required,
                "Recommended Production Qty": recommended_qty,
                "Final Approved Production Qty": final_approved,
                "Variance": final_approved - recommended_qty,
            }
        )

    plan_df = pd.DataFrame(plan_rows)

    summary_df = pd.DataFrame(
        {
            "Item Code": plan_df["Item Code"] if not plan_df.empty else pd.Series(dtype="str"),
            "Item Name": plan_df["Item Name"] if not plan_df.empty else pd.Series(dtype="str"),
            "Predicted Demand": (
                plan_df["Predicted Qty"] if not plan_df.empty else pd.Series(dtype="int")
            ),
            "Prepared Stock": (
                plan_df["Existing Usable Prepared Stock"]
                if not plan_df.empty
                else pd.Series(dtype="int")
            ),
            "Stock Confirmation Status": (
                plan_df["Stock Confirmation Status"]
                if not plan_df.empty
                else pd.Series(dtype="str")
            ),
            "Final Production Quantity": (
                plan_df["Final Approved Production Qty"]
                if not plan_df.empty
                else pd.Series(dtype="int")
            ),
        }
    )

    total_items = int(len(plan_df))
    confirmed_items = int(plan_df["Stock Entered"].sum()) if not plan_df.empty else 0
    unconfirmed_items = total_items - confirmed_items
    confirmation_pct = (
        round((confirmed_items / total_items) * 100.0, 1) if total_items > 0 else 0.0
    )
    is_fully_confirmed = total_items > 0 and unconfirmed_items == 0

    total_predicted = int(plan_df["Predicted Qty"].sum()) if not plan_df.empty else 0
    total_stock = (
        int(plan_df["Existing Usable Prepared Stock"].sum()) if not plan_df.empty else 0
    )
    total_confirmed_stock = (
        int(
            plan_df.loc[plan_df["Stock Entered"], "Existing Usable Prepared Stock"].sum()
        )
        if not plan_df.empty
        else 0
    )
    total_additional = (
        int(plan_df["Additional Production Required"].sum()) if not plan_df.empty else 0
    )
    total_recommended = (
        int(plan_df["Recommended Production Qty"].sum()) if not plan_df.empty else 0
    )
    total_final = (
        int(plan_df["Final Approved Production Qty"].sum()) if not plan_df.empty else 0
    )

    return ProductionPlanResult(
        mode=mode,
        weekday=weekday,
        target_date=target_date,
        plan_df=plan_df,
        summary_df=summary_df,
        total_items=total_items,
        confirmed_stock_items=confirmed_items,
        unconfirmed_stock_items=unconfirmed_items,
        stock_confirmation_pct=confirmation_pct,
        is_stock_fully_confirmed=is_fully_confirmed,
        total_predicted_demand=total_predicted,
        total_existing_stock=total_stock,
        total_confirmed_existing_stock=total_confirmed_stock,
        total_additional_required=total_additional,
        total_recommended_production=total_recommended,
        total_final_approved=total_final,
        stock_status_counts=status_counts,
        overridden_item_count=overridden_count,
    )


def export_production_plan_to_excel(result: ProductionPlanResult) -> bytes:
    """Export the finalized production plan and kitchen summary to an in-memory .xlsx file.

    Does not touch or modify any file on disk.
    """
    workbook = openpyxl.Workbook()

    navy_fill = PatternFill(start_color="172B4D", end_color="172B4D", fill_type="solid")
    teal_fill = PatternFill(start_color="0D9488", end_color="0D9488", fill_type="solid")
    soft_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    total_fill = PatternFill(start_color="E6F5F2", end_color="E6F5F2", fill_type="solid")
    white_bold = Font(color="FFFFFF", bold=True, size=10)
    title_font = Font(color="FFFFFF", bold=True, size=13)
    navy_bold = Font(color="172B4D", bold=True, size=10)
    body_font = Font(color="172B4D", size=10)
    thin_border_side = Side(border_style="thin", color="E2E8F0")
    cell_border = Border(
        left=thin_border_side,
        right=thin_border_side,
        top=thin_border_side,
        bottom=thin_border_side,
    )

    date_str = result.target_date.isoformat() if result.target_date else "Not Specified"

    # --- Sheet 1: Full Production Plan ---
    ws_plan = workbook.active
    ws_plan.title = "Production_Plan"

    ws_plan.merge_cells("A1:L1")
    ws_plan["A1"] = "Old Mirchi — Stock-Aware Production Plan"
    ws_plan["A1"].font = title_font
    ws_plan["A1"].fill = navy_fill
    ws_plan["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws_plan.row_dimensions[1].height = 26

    verification_label = (
        "Fully Confirmed"
        if result.is_stock_fully_confirmed
        else f"Incomplete ({result.unconfirmed_stock_items} unconfirmed)"
    )
    ws_plan["A2"] = "Target Date:"
    ws_plan["B2"] = date_str
    ws_plan["C2"] = "Weekday:"
    ws_plan["D2"] = result.weekday or "—"
    ws_plan["E2"] = "Mode:"
    ws_plan["F2"] = result.mode
    ws_plan["G2"] = "Stock Verification:"
    ws_plan["H2"] = f"{verification_label} ({result.stock_confirmation_pct:.1f}%)"
    for ref in ("A2", "C2", "E2", "G2"):
        ws_plan[ref].font = navy_bold
    for ref in ("B2", "D2", "F2", "H2"):
        ws_plan[ref].font = body_font

    plan_headers = [
        "Item Code",
        "Item Name",
        "Category",
        "Predicted Qty",
        "Existing Usable Prepared Stock",
        "Stock Confirmation Status",
        "Stock Status",
        "Recommendation Basis",
        "Additional Production Required",
        "Recommended Production Qty",
        "Final Approved Production Qty",
        "Variance",
    ]
    header_row_idx = 4
    for col_idx, header in enumerate(plan_headers, start=1):
        cell = ws_plan.cell(row=header_row_idx, column=col_idx, value=header)
        cell.font = white_bold
        cell.fill = teal_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border
    ws_plan.row_dimensions[header_row_idx].height = 28

    for r_offset, (_, row) in enumerate(result.plan_df.iterrows(), start=1):
        excel_row = header_row_idx + r_offset
        values = [
            row["Item Code"],
            row["Item Name"],
            row["Category"],
            int(row["Predicted Qty"]),
            int(row["Existing Usable Prepared Stock"]),
            row["Stock Confirmation Status"],
            row["Stock Status"],
            row["Recommendation Basis"],
            int(row["Additional Production Required"]),
            int(row["Recommended Production Qty"]),
            int(row["Final Approved Production Qty"]),
            int(row["Variance"]),
        ]
        fill = soft_fill if r_offset % 2 == 0 else None
        for col_idx, val in enumerate(values, start=1):
            c = ws_plan.cell(row=excel_row, column=col_idx, value=val)
            c.font = body_font
            c.border = cell_border
            if fill is not None:
                c.fill = fill
            if col_idx in {4, 5, 9, 10, 11, 12}:
                c.number_format = "#,##0"
                c.alignment = Alignment(horizontal="right", vertical="center")
            elif col_idx in {6, 7, 8}:
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center")

    totals_row = header_row_idx + len(result.plan_df) + 1
    ws_plan.cell(row=totals_row, column=1, value="TOTAL").font = navy_bold
    totals_map = {
        4: result.total_predicted_demand,
        5: result.total_confirmed_existing_stock,
        9: result.total_additional_required,
        10: result.total_recommended_production,
        11: result.total_final_approved,
        12: result.total_final_approved - result.total_recommended_production,
    }
    for col_idx in range(1, len(plan_headers) + 1):
        cell = ws_plan.cell(row=totals_row, column=col_idx)
        cell.fill = total_fill
        cell.border = cell_border
        if col_idx in totals_map:
            cell.value = int(totals_map[col_idx])
            cell.font = navy_bold
            cell.number_format = "#,##0"
            cell.alignment = Alignment(horizontal="right", vertical="center")

    plan_widths = [12, 32, 20, 14, 18, 18, 18, 24, 18, 18, 18, 12]
    for col_idx, width in enumerate(plan_widths, start=1):
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        ws_plan.column_dimensions[col_letter].width = width
    ws_plan.freeze_panes = f"A{header_row_idx + 1}"

    # --- Sheet 2: Kitchen Preparation Summary ---
    ws_summary = workbook.create_sheet(title="Kitchen_Summary")
    ws_summary.merge_cells("A1:F1")
    ws_summary["A1"] = f"Kitchen Preparation Summary — {result.weekday} ({date_str})"
    ws_summary["A1"].font = title_font
    ws_summary["A1"].fill = navy_fill
    ws_summary["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws_summary.row_dimensions[1].height = 26

    summary_headers = [
        "Item Code",
        "Item Name",
        "Predicted Demand",
        "Prepared Stock",
        "Stock Confirmation Status",
        "Final Production Quantity",
    ]
    for col_idx, header in enumerate(summary_headers, start=1):
        cell = ws_summary.cell(row=3, column=col_idx, value=header)
        cell.font = white_bold
        cell.fill = teal_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border
    ws_summary.row_dimensions[3].height = 26

    for r_offset, (_, row) in enumerate(result.summary_df.iterrows(), start=1):
        excel_row = 3 + r_offset
        vals = [
            row["Item Code"],
            row["Item Name"],
            int(row["Predicted Demand"]),
            int(row["Prepared Stock"]),
            row["Stock Confirmation Status"],
            int(row["Final Production Quantity"]),
        ]
        fill = soft_fill if r_offset % 2 == 0 else None
        for col_idx, val in enumerate(vals, start=1):
            c = ws_summary.cell(row=excel_row, column=col_idx, value=val)
            c.font = body_font
            c.border = cell_border
            if fill is not None:
                c.fill = fill
            if col_idx in {3, 4, 6}:
                c.number_format = "#,##0"
                c.alignment = Alignment(horizontal="right", vertical="center")
            elif col_idx == 5:
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center")

    s_totals_row = 3 + len(result.summary_df) + 1
    ws_summary.cell(row=s_totals_row, column=1, value="TOTAL").font = navy_bold
    s_totals_map = {
        3: result.total_predicted_demand,
        4: result.total_confirmed_existing_stock,
        6: result.total_final_approved,
    }
    for col_idx in range(1, 7):
        cell = ws_summary.cell(row=s_totals_row, column=col_idx)
        cell.fill = total_fill
        cell.border = cell_border
        if col_idx in s_totals_map:
            cell.value = int(s_totals_map[col_idx])
            cell.font = navy_bold
            cell.number_format = "#,##0"
            cell.alignment = Alignment(horizontal="right", vertical="center")

    summary_widths = [14, 36, 18, 18, 22, 22]
    for col_idx, width in enumerate(summary_widths, start=1):
        ws_summary.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = width
    ws_summary.freeze_panes = "A4"

    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    buffer.seek(0)
    return buffer.getvalue()
