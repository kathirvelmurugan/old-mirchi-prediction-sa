"""Central configuration constants for the Old Mirchi data module."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_EXCEL_FILENAME = "OLD_MIRCHI_MASTER_SALES_DATA.xlsx"
DEFAULT_EXCEL_PATH = DATA_DIR / DEFAULT_EXCEL_FILENAME

WORKSHEET_NAME = "Master_Sales_Data"

REQUIRED_COLUMNS: tuple[str, ...] = (
    "Date",
    "Weekday",
    "Item Code",
    "Item Name",
    "Category",
    "Qty",
    "Sales Value",
)

TEXT_COLUMNS: tuple[str, ...] = (
    "Weekday",
    "Item Code",
    "Item Name",
    "Category",
)

NUMERIC_COLUMNS: tuple[str, ...] = (
    "Qty",
    "Sales Value",
)

VALID_WEEKDAYS: frozenset[str] = frozenset(
    {
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    }
)

WEEKDAY_ABBR_MAP: dict[str, str] = {
    "mon": "monday",
    "tue": "tuesday",
    "tues": "tuesday",
    "wed": "wednesday",
    "thu": "thursday",
    "thur": "thursday",
    "thurs": "thursday",
    "fri": "friday",
    "sat": "saturday",
    "sun": "sunday",
}

PREDICTION_WEEKDAYS: tuple[str, ...] = (
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

LOOKBACK_REPORT_COUNT = 5
DEFAULT_DEMAND_TOP_N = 10

