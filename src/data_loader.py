"""Read-only Excel data loader for the Old Mirchi master sales workbook."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

import openpyxl
import pandas as pd

from src.config import DEFAULT_EXCEL_PATH, WORKSHEET_NAME


class DataLoadError(Exception):
    """Raised when the Excel workbook or target worksheet cannot be read."""


@dataclass(frozen=True)
class LoadedSalesData:
    """Container for raw data read from the Excel worksheet."""

    dataframe: pd.DataFrame
    source_name: str
    worksheet_name: str
    available_sheets: tuple[str, ...]


def _normalize_headers(raw_headers: tuple[object, ...]) -> list[str]:
    """Strip surrounding whitespace from header names while preserving labels."""
    headers: list[str] = []
    for idx, value in enumerate(raw_headers, start=1):
        if value is None or str(value).strip() == "":
            headers.append(f"Unnamed_{idx}")
        else:
            headers.append(str(value).strip())
    return headers


def load_master_sales_data(
    source: str | Path | BinaryIO | BytesIO = DEFAULT_EXCEL_PATH,
    worksheet_name: str = WORKSHEET_NAME,
    source_name: str | None = None,
) -> LoadedSalesData:
    """Load the specified worksheet strictly in read-only mode.

    Opening the workbook with ``read_only=True`` and ``data_only=True`` ensures
    the original Excel file is never modified and cached formula values are read.
    """
    is_path = isinstance(source, (str, Path))
    display_name = source_name

    if is_path:
        file_path = Path(source)
        display_name = display_name or str(file_path)
        if not file_path.exists():
            raise DataLoadError(
                f"Excel file not found: '{file_path}'. "
                "Place the workbook in the data folder or upload it using the sidebar."
            )
        if file_path.suffix.lower() not in {".xlsx", ".xlsm"}:
            raise DataLoadError(
                f"Unsupported file type '{file_path.suffix}'. Expected an .xlsx workbook."
            )
    else:
        display_name = display_name or getattr(source, "name", "Uploaded workbook")
        if hasattr(source, "seek"):
            source.seek(0)

    workbook = None
    try:
        workbook = openpyxl.load_workbook(
            filename=source,
            read_only=True,
            data_only=True,
        )
        available_sheets = tuple(workbook.sheetnames)

        if worksheet_name not in available_sheets:
            sheets_list = ", ".join(available_sheets) if available_sheets else "(none)"
            raise DataLoadError(
                f"Worksheet '{worksheet_name}' was not found in '{display_name}'. "
                f"Available worksheets: {sheets_list}."
            )

        worksheet = workbook[worksheet_name]
        rows_iter = worksheet.iter_rows(values_only=True)

        header_row = next(rows_iter, None)
        if header_row is None:
            raise DataLoadError(
                f"Worksheet '{worksheet_name}' in '{display_name}' is empty."
            )

        # Trim trailing completely empty header cells that openpyxl may emit
        last_non_empty = len(header_row)
        while last_non_empty > 0 and (
            header_row[last_non_empty - 1] is None
            or str(header_row[last_non_empty - 1]).strip() == ""
        ):
            last_non_empty -= 1

        if last_non_empty == 0:
            raise DataLoadError(
                f"Header row in worksheet '{worksheet_name}' is completely empty."
            )

        headers = _normalize_headers(header_row[:last_non_empty])

        data_rows: list[tuple[object, ...]] = []
        for row in rows_iter:
            sliced = row[:last_non_empty]
            # Skip completely blank trailing/spacer rows
            if all(cell is None or str(cell).strip() == "" for cell in sliced):
                continue
            if len(sliced) < last_non_empty:
                sliced = sliced + (None,) * (last_non_empty - len(sliced))
            data_rows.append(sliced)

        df = pd.DataFrame(data_rows, columns=headers)

        return LoadedSalesData(
            dataframe=df,
            source_name=display_name,
            worksheet_name=worksheet_name,
            available_sheets=available_sheets,
        )
    except DataLoadError:
        raise
    except Exception as exc:
        raise DataLoadError(
            f"Failed to read '{display_name}' (worksheet '{worksheet_name}'): {exc}"
        ) from exc
    finally:
        if workbook is not None:
            workbook.close()
