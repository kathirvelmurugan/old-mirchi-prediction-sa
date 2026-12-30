"""Independent unit tests for the Phase 2 Sales Prediction Engine."""

from __future__ import annotations

import unittest
from datetime import date

import pandas as pd

from src.data_loader import load_master_sales_data
from src.predictor import (
    generate_sales_prediction,
    get_historical_weekday_dates,
    round_half_up,
    suggest_next_target_date,
)
from src.validator import validate_sales_data


class TestSalesPredictorSynthetic(unittest.TestCase):
    """Edge-case tests using minimal synthetic DataFrames."""

    def test_round_half_up_for_whole_portions(self) -> None:
        self.assertEqual(round_half_up(2.5), 3)
        self.assertEqual(round_half_up(3.5), 4)
        self.assertEqual(round_half_up(3.49), 3)
        self.assertEqual(round_half_up(0.0), 0)

    def test_strictly_before_target_date_and_latest_five(self) -> None:
        thursdays = [
            date(2026, 11, 5),
            date(2026, 11, 12),
            date(2026, 11, 19),
            date(2026, 11, 26),
            date(2026, 12, 3),
            date(2026, 12, 10),
            date(2026, 12, 17),  # target date itself — must be excluded!
            date(2026, 12, 24),  # future date — must be excluded!
        ]
        rows = [
            {
                "Date": d,
                "Weekday": "Thursday",
                "Item Code": "A1",
                "Item Name": "Item A",
                "Category": "Cat1",
                "Qty": 10,
                "Sales Value": 1000.0,
            }
            for d in thursdays
        ]
        df = pd.DataFrame(rows)
        selected = get_historical_weekday_dates(
            df, weekday="Thursday", target_date=date(2026, 12, 17), lookback_count=5
        )
        self.assertEqual(
            selected,
            [
                date(2026, 11, 12),
                date(2026, 11, 19),
                date(2026, 11, 26),
                date(2026, 12, 3),
                date(2026, 12, 10),
            ],
        )

    def test_missing_reports_distinguished_from_zero_sales(self) -> None:
        # 5 Fridays strictly before 2026-12-25
        fridays = [
            date(2026, 11, 20),
            date(2026, 11, 27),
            date(2026, 12, 4),
            date(2026, 12, 11),
            date(2026, 12, 18),
        ]
        rows = [
            # Item M1: only present on 2 dates (10 and 20) -> 3 missing reports, 0 zero-sales
            # Average over reported = (10 + 20) / 2 = 15.0 (NOT 6.0!)
            {
                "Date": fridays[0], "Weekday": "Friday",
                "Item Code": "M1", "Item Name": "Missing Item", "Category": "Snacks",
                "Qty": 10, "Sales Value": 500.0,
            },
            {
                "Date": fridays[4], "Weekday": "Friday",
                "Item Code": "M1", "Item Name": "Missing Item Renamed", "Category": "Snacks",
                "Qty": 20, "Sales Value": 1000.0,
            },
            # Item Z1: present on all 5 dates, with genuine Qty=0 on 2 dates
            # Average over reported = (10 + 0 + 10 + 0 + 5) / 5 = 5.0
            {
                "Date": fridays[0], "Weekday": "Friday",
                "Item Code": "Z1", "Item Name": "Zero Sales Item", "Category": "Snacks",
                "Qty": 10, "Sales Value": 1000.0,
            },
            {
                "Date": fridays[1], "Weekday": "Friday",
                "Item Code": "Z1", "Item Name": "Zero Sales Item", "Category": "Snacks",
                "Qty": 0, "Sales Value": 0.0,
            },
            {
                "Date": fridays[2], "Weekday": "Friday",
                "Item Code": "Z1", "Item Name": "Zero Sales Item", "Category": "Snacks",
                "Qty": 10, "Sales Value": 1000.0,
            },
            {
                "Date": fridays[3], "Weekday": "Friday",
                "Item Code": "Z1", "Item Name": "Zero Sales Item", "Category": "Snacks",
                "Qty": 0, "Sales Value": 0.0,
            },
            {
                "Date": fridays[4], "Weekday": "Friday",
                "Item Code": "Z1", "Item Name": "Zero Sales Item", "Category": "Snacks",
                "Qty": 5, "Sales Value": 500.0,
            },
        ]
        result = generate_sales_prediction(
            pd.DataFrame(rows),
            weekday="Friday",
            target_date=date(2026, 12, 25),
        )
        preds = result.predictions_df.set_index("Item Code")

        # Matched by Item Code, using latest Item Name
        self.assertEqual(preds.loc["M1", "Item Name"], "Missing Item Renamed")
        self.assertEqual(preds.loc["M1", "Reports Present"], "2/5")
        self.assertEqual(int(preds.loc["M1", "Missing Reports"]), 3)
        self.assertEqual(int(preds.loc["M1", "Zero-Sales Count"]), 0)
        self.assertEqual(preds.loc["M1", "Data Status"], "Missing Reports")
        self.assertAlmostEqual(float(preds.loc["M1", "Average Qty"]), 15.0)
        self.assertEqual(int(preds.loc["M1", "Predicted Qty"]), 15)
        self.assertAlmostEqual(float(preds.loc["M1", "Unit Price"]), 50.0)
        self.assertAlmostEqual(float(preds.loc["M1", "Predicted Sales Value"]), 750.0)
        self.assertTrue(pd.isna(preds.loc["M1", fridays[1].isoformat()]))

        # Zero-sales item
        self.assertEqual(preds.loc["Z1", "Reports Present"], "5/5")
        self.assertEqual(int(preds.loc["Z1", "Missing Reports"]), 0)
        self.assertEqual(int(preds.loc["Z1", "Zero-Sales Count"]), 2)
        self.assertEqual(preds.loc["Z1", "Data Status"], "Zero-Sales Recorded")
        self.assertAlmostEqual(float(preds.loc["Z1", "Average Qty"]), 5.0)
        self.assertEqual(int(preds.loc["Z1", "Predicted Qty"]), 5)
        self.assertEqual(float(preds.loc["Z1", fridays[1].isoformat()]), 0.0)
        self.assertAlmostEqual(float(preds.loc["Z1", "Unit Price"]), 100.0)
        self.assertAlmostEqual(float(preds.loc["Z1", "Predicted Sales Value"]), 500.0)

    def test_pricing_fallback_to_all_prior_dates(self) -> None:
        rows = [
            # Earlier Wednesday sale gives fallback price = 200.0
            {
                "Date": date(2026, 11, 18), "Weekday": "Wednesday",
                "Item Code": "F1", "Item Name": "Fallback Item", "Category": "Drinks",
                "Qty": 2, "Sales Value": 400.0,
            },
            # Target Saturday window has only Qty = 0
            {
                "Date": date(2026, 12, 19), "Weekday": "Saturday",
                "Item Code": "F1", "Item Name": "Fallback Item", "Category": "Drinks",
                "Qty": 0, "Sales Value": 0.0,
            },
        ]
        result = generate_sales_prediction(
            pd.DataFrame(rows),
            weekday="Saturday",
            target_date=date(2026, 12, 26),
        )
        preds = result.predictions_df.set_index("Item Code")
        self.assertAlmostEqual(float(preds.loc["F1", "Unit Price"]), 200.0)
        self.assertEqual(preds.loc["F1", "Price Source"], "All Prior Dates")
        self.assertEqual(len(result.warnings), 1)  # < 5 reports warning

    def test_mismatched_target_weekday_emits_warning(self) -> None:
        rows = [
            {
                "Date": date(2026, 12, 20), "Weekday": "Sunday",
                "Item Code": "S1", "Item Name": "Sunday Item", "Category": "Main",
                "Qty": 5, "Sales Value": 500.0,
            }
        ]
        # 2026-12-26 is Saturday, not Sunday
        result = generate_sales_prediction(
            pd.DataFrame(rows),
            weekday="Sunday",
            target_date=date(2026, 12, 26),
            lookback_count=1,
        )
        self.assertTrue(any("falls on a Saturday" in w for w in result.warnings))

    def test_suggest_next_target_date(self) -> None:
        df = pd.DataFrame([{"Date": date(2026, 12, 23)}])  # Wednesday
        self.assertEqual(suggest_next_target_date(df, "Thursday"), date(2026, 12, 24))
        self.assertEqual(suggest_next_target_date(df, "Friday"), date(2026, 12, 25))
        self.assertEqual(suggest_next_target_date(df, "Saturday"), date(2026, 12, 26))
        self.assertEqual(suggest_next_target_date(df, "Sunday"), date(2026, 12, 27))


class TestSalesPredictorRealWorkbook(unittest.TestCase):
    """Read-only smoke tests against the real Old Mirchi Excel workbook."""

    @classmethod
    def setUpClass(cls) -> None:
        loaded = load_master_sales_data()
        validation = validate_sales_data(loaded.dataframe)
        assert validation.is_valid, f"Validation failed: {validation.errors}"
        cls.df = validation.cleaned_df

    def test_predictions_for_all_four_weekend_days(self) -> None:
        expected_targets = {
            "Thursday": date(2026, 12, 24),
            "Friday": date(2026, 12, 25),
            "Saturday": date(2026, 12, 26),
            "Sunday": date(2026, 12, 27),
        }
        for weekday, target_date in expected_targets.items():
            res = generate_sales_prediction(
                self.df,
                weekday=weekday,
                target_date=target_date,
            )
            self.assertEqual(len(res.selected_dates), 5)
            self.assertTrue(all(d < target_date for d in res.selected_dates))
            self.assertGreater(res.total_items, 0)
            self.assertGreater(res.total_predicted_qty, 0)
            self.assertGreater(res.total_predicted_sales, 0.0)
            self.assertEqual(len(res.daily_history_df), 5)
            # Predicted Qty must be integer whole portions
            self.assertTrue(
                pd.api.types.is_integer_dtype(res.predictions_df["Predicted Qty"])
            )


if __name__ == "__main__":
    unittest.main()
