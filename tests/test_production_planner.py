"""Independent unit tests for Phase 3: Stock-Aware Production Planning."""

from __future__ import annotations

from datetime import date
from io import BytesIO
import unittest

import openpyxl
import pandas as pd

from src.data_loader import load_master_sales_data
from src.predictor import generate_sales_prediction
from src.production_planner import (
    MODE_FORECAST_ONLY,
    MODE_STOCK_ADJUSTED,
    STOCK_STATUS_EXCESS,
    STOCK_STATUS_NO_STOCK,
    STOCK_STATUS_NOT_ENTERED,
    STOCK_STATUS_PARTIAL,
    STOCK_STATUS_SUFFICIENT,
    build_production_plan,
    export_production_plan_to_excel,
    normalize_non_negative_int,
)
from src.validator import validate_sales_data


def _sample_predictions() -> pd.DataFrame:
    """Minimal synthetic forecast rows for deterministic unit testing."""
    return pd.DataFrame(
        [
            {"Item Code": "A1", "Item Name": "Item Alpha", "Category": "Mains", "Predicted Qty": 20},
            {"Item Code": "B2", "Item Name": "Item Beta", "Category": "Snacks", "Predicted Qty": 15},
            {"Item Code": "C3", "Item Name": "Item Gamma", "Category": "Drinks", "Predicted Qty": 10},
            {"Item Code": "D4", "Item Name": "Item Delta", "Category": "Desserts", "Predicted Qty": 8},
            {"Item Code": "E5", "Item Name": "Item Epsilon", "Category": "Soups", "Predicted Qty": 12},
        ]
    )


class TestProductionPlanner(unittest.TestCase):
    """Covers all Phase 3 calculation, status, validation, and export rules."""

    def test_1_forecast_only_production(self) -> None:
        df = _sample_predictions()
        res = build_production_plan(
            df,
            mode=MODE_FORECAST_ONLY,
            stock_entries={"A1": 10, "B2": 15},
            target_date=date(2026, 12, 24),
            weekday="Thursday",
        )
        # Forecast Only ignores prepared stock for additional/recommended calculation
        self.assertEqual(res.total_predicted_demand, 65)
        self.assertEqual(res.total_existing_stock, 25)
        self.assertEqual(res.total_additional_required, 65)
        self.assertEqual(res.total_recommended_production, 65)
        self.assertEqual(res.total_final_approved, 65)

    def test_2_stock_adjusted_production(self) -> None:
        df = _sample_predictions()
        res = build_production_plan(
            df,
            mode=MODE_STOCK_ADJUSTED,
            stock_entries={"A1": 5, "B2": 15, "C3": 0},
        )
        plan = res.plan_df.set_index("Item Code")
        # Partial stock: 20 - 5 = 15
        self.assertEqual(int(plan.loc["A1", "Additional Production Required"]), 15)
        self.assertEqual(plan.loc["A1", "Stock Status"], STOCK_STATUS_PARTIAL)
        # Sufficient stock: 15 - 15 = 0
        self.assertEqual(int(plan.loc["B2", "Additional Production Required"]), 0)
        self.assertEqual(plan.loc["B2", "Stock Status"], STOCK_STATUS_SUFFICIENT)
        # Totals: predicted=65, stock=20, additional=45
        self.assertEqual(res.total_existing_stock, 20)
        self.assertEqual(res.total_additional_required, 45)
        self.assertEqual(res.total_final_approved, 45)

    def test_3_stock_exceeding_predicted_demand(self) -> None:
        df = _sample_predictions()
        res = build_production_plan(
            df,
            mode=MODE_STOCK_ADJUSTED,
            stock_entries={"A1": 35},  # exceeds 20
        )
        plan = res.plan_df.set_index("Item Code")
        self.assertEqual(int(plan.loc["A1", "Additional Production Required"]), 0)
        self.assertEqual(int(plan.loc["A1", "Recommended Production Qty"]), 0)
        self.assertEqual(int(plan.loc["A1", "Final Approved Production Qty"]), 0)
        self.assertEqual(plan.loc["A1", "Stock Status"], STOCK_STATUS_EXCESS)

    def test_4_zero_prepared_stock_confirmed(self) -> None:
        df = _sample_predictions()
        res = build_production_plan(
            df,
            mode=MODE_STOCK_ADJUSTED,
            stock_entries={"A1": 0},  # explicitly confirmed zero
        )
        plan = res.plan_df.set_index("Item Code")
        self.assertTrue(bool(plan.loc["A1", "Stock Entered"]))
        self.assertEqual(int(plan.loc["A1", "Existing Usable Prepared Stock"]), 0)
        self.assertEqual(plan.loc["A1", "Stock Status"], STOCK_STATUS_NO_STOCK)
        self.assertEqual(int(plan.loc["A1", "Additional Production Required"]), 20)

    def test_5_missing_stock_entry_distinguished_from_zero(self) -> None:
        df = _sample_predictions()
        res = build_production_plan(
            df,
            mode=MODE_STOCK_ADJUSTED,
            stock_entries={"A1": 0, "B2": None},  # C3 omitted, B2 None
        )
        plan = res.plan_df.set_index("Item Code")
        # Confirmed zero vs unentered
        self.assertEqual(plan.loc["A1", "Stock Status"], STOCK_STATUS_NO_STOCK)
        self.assertEqual(plan.loc["B2", "Stock Status"], STOCK_STATUS_NOT_ENTERED)
        self.assertEqual(plan.loc["C3", "Stock Status"], STOCK_STATUS_NOT_ENTERED)
        self.assertFalse(bool(plan.loc["B2", "Stock Entered"]))
        self.assertEqual(int(plan.loc["B2", "Existing Usable Prepared Stock"]), 0)
        self.assertEqual(res.stock_status_counts[STOCK_STATUS_NOT_ENTERED], 4)
        self.assertEqual(res.stock_status_counts[STOCK_STATUS_NO_STOCK], 1)

    def test_6_manual_quantity_override(self) -> None:
        df = _sample_predictions()
        res = build_production_plan(
            df,
            mode=MODE_STOCK_ADJUSTED,
            stock_entries={"A1": 5},
            approved_overrides={"A1": 18, "D4": 10},
        )
        plan = res.plan_df.set_index("Item Code")
        # A1 recommended = 15, overridden = 18 (variance +3)
        self.assertEqual(int(plan.loc["A1", "Recommended Production Qty"]), 15)
        self.assertEqual(int(plan.loc["A1", "Final Approved Production Qty"]), 18)
        self.assertEqual(int(plan.loc["A1", "Variance"]), 3)
        # D4 recommended = 8, overridden = 10 (variance +2)
        self.assertEqual(int(plan.loc["D4", "Final Approved Production Qty"]), 10)
        self.assertEqual(res.overridden_item_count, 2)
        self.assertEqual(res.total_final_approved, res.total_recommended_production + 5)

    def test_7_negative_and_invalid_quantity_rejection(self) -> None:
        df = _sample_predictions()
        with self.assertRaises(ValueError):
            build_production_plan(df, stock_entries={"A1": -1})
        with self.assertRaises(ValueError):
            build_production_plan(df, approved_overrides={"A1": -5})
        with self.assertRaises(ValueError):
            normalize_non_negative_int(2.5, "Stock")
        with self.assertRaises(ValueError):
            normalize_non_negative_int("abc", "Stock")
        with self.assertRaises(ValueError):
            normalize_non_negative_int(True, "Stock")

    def test_8_excel_export_correctness(self) -> None:
        df = _sample_predictions()
        res = build_production_plan(
            df,
            mode=MODE_STOCK_ADJUSTED,
            stock_entries={"A1": 5, "B2": 15, "C3": 12, "D4": 0},
            approved_overrides={"A1": 17},
            target_date=date(2026, 12, 24),
            weekday="Thursday",
        )
        xlsx_bytes = export_production_plan_to_excel(res)
        self.assertGreater(len(xlsx_bytes), 0)

        wb = openpyxl.load_workbook(BytesIO(xlsx_bytes), read_only=True, data_only=True)
        try:
            self.assertEqual(wb.sheetnames, ["Production_Plan", "Kitchen_Summary"])
            ws_plan = wb["Production_Plan"]
            rows = list(ws_plan.iter_rows(values_only=True))
            # Header row at index 3 (Excel row 4)
            self.assertEqual(rows[3][0], "Item Code")
            self.assertEqual(rows[3][5], "Stock Confirmation Status")
            self.assertEqual(rows[3][7], "Recommendation Basis")
            self.assertEqual(rows[3][10], "Final Approved Production Qty")
            # 5 data rows + totals row
            self.assertEqual(rows[4][0], "A1")
            self.assertEqual(rows[4][5], "Confirmed")
            self.assertEqual(rows[4][10], 17)
            self.assertEqual(rows[8][0], "E5")
            self.assertEqual(rows[8][5], "Unconfirmed")
            totals_row = rows[9]
            self.assertEqual(totals_row[0], "TOTAL")
            self.assertEqual(totals_row[3], res.total_predicted_demand)
            self.assertEqual(totals_row[4], res.total_confirmed_existing_stock)
            self.assertEqual(totals_row[10], res.total_final_approved)

            ws_sum = wb["Kitchen_Summary"]
            s_rows = list(ws_sum.iter_rows(values_only=True))
            self.assertEqual(s_rows[2][0], "Item Code")
            self.assertEqual(s_rows[2][3], "Prepared Stock")
            self.assertEqual(s_rows[2][4], "Stock Confirmation Status")
            self.assertEqual(s_rows[2][5], "Final Production Quantity")
            self.assertEqual(s_rows[8][0], "TOTAL")
            self.assertEqual(s_rows[8][5], res.total_final_approved)
        finally:
            wb.close()

    def test_9_real_workbook_integration_regression(self) -> None:
        loaded = load_master_sales_data()
        validation = validate_sales_data(loaded.dataframe)
        self.assertTrue(validation.is_valid)
        pred = generate_sales_prediction(
            validation.cleaned_df,
            weekday="Thursday",
            target_date=date(2026, 12, 24),
        )
        plan = build_production_plan(
            pred.predictions_df,
            mode=MODE_STOCK_ADJUSTED,
            stock_entries={},
            target_date=pred.target_date,
            weekday=pred.weekday,
        )
        self.assertEqual(len(plan.plan_df), pred.total_items)
        self.assertEqual(plan.total_predicted_demand, pred.total_predicted_qty)
        self.assertEqual(plan.total_existing_stock, 0)
        self.assertEqual(plan.total_additional_required, pred.total_predicted_qty)
        self.assertEqual(
            plan.stock_status_counts[STOCK_STATUS_NOT_ENTERED], pred.total_items
        )

    def test_10_incomplete_stock_confirmation_metrics_and_basis(self) -> None:
        df = _sample_predictions()
        res = build_production_plan(
            df,
            mode=MODE_STOCK_ADJUSTED,
            stock_entries={"A1": 5, "B2": 0},  # 2 confirmed, 3 unconfirmed
        )
        self.assertEqual(res.total_items, 5)
        self.assertEqual(res.confirmed_stock_items, 2)
        self.assertEqual(res.unconfirmed_stock_items, 3)
        self.assertAlmostEqual(res.stock_confirmation_pct, 40.0)
        self.assertFalse(res.is_stock_fully_confirmed)
        self.assertEqual(res.total_confirmed_existing_stock, 5)

        plan = res.plan_df.set_index("Item Code")
        self.assertEqual(plan.loc["A1", "Stock Confirmation Status"], "Confirmed")
        self.assertEqual(plan.loc["A1", "Recommendation Basis"], "Verified (Confirmed Stock)")
        self.assertEqual(plan.loc["B2", "Stock Confirmation Status"], "Confirmed")
        self.assertEqual(plan.loc["B2", "Stock Status"], STOCK_STATUS_NO_STOCK)
        self.assertEqual(plan.loc["C3", "Stock Confirmation Status"], "Unconfirmed")
        self.assertEqual(
            plan.loc["C3", "Recommendation Basis"],
            "Provisional (Unconfirmed Stock)",
        )

    def test_11_fully_confirmed_zero_stock_regression(self) -> None:
        df = _sample_predictions()
        all_zero_confirmed = {code: 0 for code in df["Item Code"]}
        res = build_production_plan(
            df,
            mode=MODE_STOCK_ADJUSTED,
            stock_entries=all_zero_confirmed,
        )
        self.assertEqual(res.total_items, 5)
        self.assertEqual(res.confirmed_stock_items, 5)
        self.assertEqual(res.unconfirmed_stock_items, 0)
        self.assertAlmostEqual(res.stock_confirmation_pct, 100.0)
        self.assertTrue(res.is_stock_fully_confirmed)
        self.assertEqual(res.total_confirmed_existing_stock, 0)
        self.assertEqual(res.stock_status_counts[STOCK_STATUS_NO_STOCK], 5)
        self.assertEqual(res.stock_status_counts[STOCK_STATUS_NOT_ENTERED], 0)
        self.assertTrue((res.plan_df["Stock Confirmation Status"] == "Confirmed").all())
        self.assertTrue(
            (res.plan_df["Recommendation Basis"] == "Verified (Confirmed Stock)").all()
        )


if __name__ == "__main__":
    unittest.main()
