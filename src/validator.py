"""Schema and data-quality validation for the Master_Sales_Data worksheet."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.config import (
    NUMERIC_COLUMNS,
    REQUIRED_COLUMNS,
    TEXT_COLUMNS,
    VALID_WEEKDAYS,
    WEEKDAY_ABBR_MAP,
)


@dataclass(frozen=True)
class SummaryMetrics:
    """High-level KPIs computed from validated historical sales data."""

    total_records: int
    unique_dates: int
    unique_items: int
    total_sales_value: float


@dataclass
class ValidationResult:
    """Outcome of validating the raw Master_Sales_Data DataFrame."""

    is_valid: bool
    cleaned_df: pd.DataFrame
    summary: SummaryMetrics
    column_report: pd.DataFrame
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)
    extra_columns: list[str] = field(default_factory=list)


def _is_blank_series(series: pd.Series) -> pd.Series:
    """Return a boolean mask where values are null or whitespace-only strings."""
    is_null = series.isna()
    as_text = series.astype("string").str.strip()
    is_empty = as_text.fillna("").eq("")
    return is_null | is_empty


def _normalize_weekday(value: object) -> str | None:
    """Normalize full or abbreviated weekday names to lowercase full names."""
    if value is None or pd.isna(value):
        return None
    text = str(value).strip().lower()
    if text in VALID_WEEKDAYS:
        return text
    return WEEKDAY_ABBR_MAP.get(text)


def _compute_summary(df: pd.DataFrame) -> SummaryMetrics:
    """Calculate core KPI metrics safely even if some columns have missing data."""
    total_records = int(len(df))

    if "Date" in df.columns:
        unique_dates = int(df["Date"].dropna().nunique())
    else:
        unique_dates = 0

    if "Item Code" in df.columns:
        item_codes = df["Item Code"].astype("string").str.strip()
        unique_items = int(item_codes.replace("", pd.NA).dropna().nunique())
    elif "Item Name" in df.columns:
        item_names = df["Item Name"].astype("string").str.strip()
        unique_items = int(item_names.replace("", pd.NA).dropna().nunique())
    else:
        unique_items = 0

    if "Sales Value" in df.columns:
        sales_numeric = pd.to_numeric(df["Sales Value"], errors="coerce")
        total_sales_value = float(np.nansum(sales_numeric.to_numpy(dtype=float)))
    else:
        total_sales_value = 0.0

    return SummaryMetrics(
        total_records=total_records,
        unique_dates=unique_dates,
        unique_items=unique_items,
        total_sales_value=total_sales_value,
    )


def validate_sales_data(raw_df: pd.DataFrame) -> ValidationResult:
    """Validate required columns, data types, nulls, weekdays, and numeric bounds.

    This function works strictly on a copy of ``raw_df`` and never writes back
    to any file on disk.
    """
    errors: list[str] = []
    warnings: list[str] = []

    df = raw_df.copy()
    df.columns = [str(col).strip() for col in df.columns]

    missing_columns = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    extra_columns = [col for col in df.columns if col not in REQUIRED_COLUMNS]

    if missing_columns:
        errors.append(
            f"Missing required column(s): {', '.join(missing_columns)}."
        )

    if extra_columns:
        warnings.append(
            f"Additional non-standard column(s) found and preserved: "
            f"{', '.join(extra_columns)}."
        )

    if len(df) == 0:
        errors.append("The worksheet contains no data rows.")

    column_rows: list[dict[str, object]] = []
    total_rows = len(df)

    # 1. Validate Date column
    parsed_dates: pd.Series | None = None
    if "Date" in df.columns:
        raw_dates = df["Date"]
        blank_date_mask = _is_blank_series(raw_dates)
        parsed_dates = pd.to_datetime(raw_dates, errors="coerce", format="mixed")
        invalid_date_mask = parsed_dates.isna() & ~blank_date_mask

        blank_count = int(blank_date_mask.sum())
        invalid_count = int(invalid_date_mask.sum())

        status = "OK"
        notes: list[str] = []
        if blank_count > 0:
            errors.append(f"Column 'Date' has {blank_count} missing/blank value(s).")
            notes.append(f"{blank_count} blank")
            status = "Error"
        if invalid_count > 0:
            errors.append(
                f"Column 'Date' has {invalid_count} unparseable date value(s)."
            )
            notes.append(f"{invalid_count} invalid format")
            status = "Error"

        df["Date"] = parsed_dates.dt.date
        column_rows.append(
            {
                "Column": "Date",
                "Expected Type": "Date",
                "Null / Blank": blank_count,
                "Invalid Values": invalid_count,
                "Unique Values": int(parsed_dates.dropna().nunique()),
                "Status": status,
                "Notes": "; ".join(notes) if notes else "Valid dates",
            }
        )
    else:
        column_rows.append(
            {
                "Column": "Date",
                "Expected Type": "Date",
                "Null / Blank": total_rows,
                "Invalid Values": 0,
                "Unique Values": 0,
                "Status": "Missing",
                "Notes": "Required column not found",
            }
        )

    # 2. Validate text columns (Weekday, Item Code, Item Name, Category)
    for col in TEXT_COLUMNS:
        if col not in df.columns:
            column_rows.append(
                {
                    "Column": col,
                    "Expected Type": "Text",
                    "Null / Blank": total_rows,
                    "Invalid Values": 0,
                    "Unique Values": 0,
                    "Status": "Missing",
                    "Notes": "Required column not found",
                }
            )
            continue

        raw_series = df[col]
        blank_mask = _is_blank_series(raw_series)
        blank_count = int(blank_mask.sum())
        cleaned_text = raw_series.astype("string").str.strip()
        df[col] = cleaned_text.mask(blank_mask, pd.NA)

        invalid_count = 0
        status = "OK"
        notes = []

        if blank_count > 0:
            errors.append(f"Column '{col}' has {blank_count} missing/blank value(s).")
            notes.append(f"{blank_count} blank")
            status = "Error"

        if col == "Weekday":
            normalized = raw_series.map(_normalize_weekday)
            invalid_weekday_mask = normalized.isna() & ~blank_mask
            invalid_count = int(invalid_weekday_mask.sum())
            if invalid_count > 0:
                errors.append(
                    f"Column 'Weekday' has {invalid_count} unrecognized weekday name(s)."
                )
                notes.append(f"{invalid_count} invalid weekday")
                status = "Error"

            if parsed_dates is not None:
                expected_weekday = parsed_dates.dt.day_name().str.lower()
                comparable_mask = (
                    parsed_dates.notna()
                    & normalized.notna()
                )
                mismatch_count = int(
                    (normalized[comparable_mask] != expected_weekday[comparable_mask]).sum()
                )
                if mismatch_count > 0:
                    warnings.append(
                        f"{mismatch_count} row(s) have a 'Weekday' value that does not "
                        "match the day of week derived from 'Date'."
                    )
                    notes.append(f"{mismatch_count} mismatch vs Date")
                    if status == "OK":
                        status = "Warning"

        unique_count = int(df[col].dropna().nunique())
        column_rows.append(
            {
                "Column": col,
                "Expected Type": "Text" if col != "Weekday" else "Weekday Name",
                "Null / Blank": blank_count,
                "Invalid Values": invalid_count,
                "Unique Values": unique_count,
                "Status": status,
                "Notes": "; ".join(notes) if notes else "Valid text values",
            }
        )

    # 3. Validate numeric columns (Qty, Sales Value)
    for col in NUMERIC_COLUMNS:
        if col not in df.columns:
            column_rows.append(
                {
                    "Column": col,
                    "Expected Type": "Numeric",
                    "Null / Blank": total_rows,
                    "Invalid Values": 0,
                    "Unique Values": 0,
                    "Status": "Missing",
                    "Notes": "Required column not found",
                }
            )
            continue

        raw_series = df[col]
        blank_mask = _is_blank_series(raw_series)
        numeric_series = pd.to_numeric(raw_series, errors="coerce")
        invalid_mask = numeric_series.isna() & ~blank_mask

        blank_count = int(blank_mask.sum())
        invalid_count = int(invalid_mask.sum())
        negative_count = int((numeric_series < 0).sum())
        zero_count = int((numeric_series == 0).sum())

        df[col] = numeric_series
        status = "OK"
        notes = []

        if blank_count > 0:
            errors.append(f"Column '{col}' has {blank_count} missing/blank value(s).")
            notes.append(f"{blank_count} blank")
            status = "Error"
        if invalid_count > 0:
            errors.append(
                f"Column '{col}' has {invalid_count} non-numeric value(s)."
            )
            notes.append(f"{invalid_count} non-numeric")
            status = "Error"
        if negative_count > 0:
            warnings.append(
                f"Column '{col}' contains {negative_count} negative value(s) "
                "(e.g., returns or adjustments)."
            )
            notes.append(f"{negative_count} negative")
            if status == "OK":
                status = "Warning"
        if zero_count > 0:
            notes.append(f"{zero_count} zero")

        column_rows.append(
            {
                "Column": col,
                "Expected Type": "Numeric",
                "Null / Blank": blank_count,
                "Invalid Values": invalid_count,
                "Unique Values": int(numeric_series.dropna().nunique()),
                "Status": status,
                "Notes": "; ".join(notes) if notes else "Valid numeric values",
            }
        )

    # 4. Duplicate row checks (warnings only)
    if total_rows > 0:
        exact_dups = int(df.duplicated().sum())
        if exact_dups > 0:
            warnings.append(
                f"Found {exact_dups} exact duplicate row(s) in the worksheet."
            )

        if {"Date", "Item Code"}.issubset(df.columns):
            key_dups = int(df.duplicated(subset=["Date", "Item Code"]).sum())
            if key_dups > 0:
                warnings.append(
                    f"Found {key_dups} duplicate (Date, Item Code) combination(s)."
                )

    summary = _compute_summary(df)
    column_report = pd.DataFrame(column_rows)
    is_valid = len(errors) == 0

    return ValidationResult(
        is_valid=is_valid,
        cleaned_df=df,
        summary=summary,
        column_report=column_report,
        errors=errors,
        warnings=warnings,
        missing_columns=missing_columns,
        extra_columns=extra_columns,
    )
