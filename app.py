"""Old Mirchi Restaurant Intelligence — Streamlit SaaS application shell.

Presentation, navigation, and layout only. All Excel loading, validation,
historical filtering, and sales prediction calculations delegate directly
to the unchanged backend modules under ``src/``.
"""

from __future__ import annotations

from html import escape
from io import BytesIO

import pandas as pd
import plotly.express as px
import streamlit as st

from src.config import DEFAULT_EXCEL_FILENAME, DEFAULT_EXCEL_PATH, WORKSHEET_NAME
from src.data_loader import DataLoadError, LoadedSalesData, load_master_sales_data
from src.prediction_view import render_sales_prediction_page
from src.production_view import render_production_planning_page
from src.ui_theme import (
    COLOR_EMERALD,
    COLOR_NAVY,
    COLOR_TEAL,
    apply_chart_theme,
    compact_html,
    format_inr,
    inject_saas_theme,
    render_kpi_cards,
    render_meta_bar,
    render_page_header,
    render_section_header,
    render_sidebar_brand,
    render_workbook_connection_card,
)
from src.validator import ValidationResult, validate_sales_data

NAV_DASHBOARD = "Dashboard"
NAV_HISTORICAL = "Historical Sales"
NAV_PREDICTION = "Sales Prediction"
NAV_VALIDATION = "Data Validation"
NAV_PRODUCTION = "Production Planning"


def _filter_dataframe(
    df: pd.DataFrame,
    search_query: str,
    selected_categories: list[str],
    selected_weekdays: list[str],
) -> pd.DataFrame:
    """Apply header filters and case-insensitive text search across rows."""
    filtered = df

    if selected_categories and "Category" in filtered.columns:
        filtered = filtered[filtered["Category"].isin(selected_categories)]

    if selected_weekdays and "Weekday" in filtered.columns:
        filtered = filtered[filtered["Weekday"].isin(selected_weekdays)]

    query = search_query.strip()
    if query:
        # Build a row-wise match across all columns without mutating the source frame
        text_df = filtered.astype("string").fillna("")
        match_mask = text_df.apply(
            lambda col: col.str.contains(query, case=False, regex=False)
        ).any(axis=1)
        filtered = filtered[match_mask]

    return filtered


def _render_dashboard_page(loaded: LoadedSalesData, result: ValidationResult) -> None:
    """Render a compact, balanced Executive Dashboard from real workbook data."""
    df = result.cleaned_df
    summary = result.summary

    date_min = df["Date"].dropna().min() if "Date" in df.columns else None
    date_max = df["Date"].dropna().max() if "Date" in df.columns else None
    range_label = (
        f"{date_min} to {date_max}"
        if date_min is not None and date_max is not None
        else "No dates"
    )
    status_badge = (
        ("✓ Validated", "emerald") if result.is_valid else ("! Review Validation", "amber")
    )

    render_page_header(
        title="Executive Dashboard",
        subtitle="Old Mirchi sales overview aggregated directly from Master_Sales_Data.",
        badges=[(f"📅 {range_label}", "neutral"), status_badge],
    )

    avg_daily_sales = (
        summary.total_sales_value / summary.unique_dates
        if summary.unique_dates > 0
        else 0.0
    )
    avg_records_per_day = (
        summary.total_records / summary.unique_dates
        if summary.unique_dates > 0
        else 0.0
    )

    render_kpi_cards(
        [
            {
                "label": "Total Sales Value",
                "value": format_inr(summary.total_sales_value),
                "sub": f"Avg {format_inr(avg_daily_sales)} / day",
                "icon": "💰",
                "tone": "emerald",
            },
            {
                "label": "Total Records",
                "value": f"{summary.total_records:,}",
                "sub": f"Avg {avg_records_per_day:,.1f} rows / day",
                "icon": "🧾",
                "tone": "navy",
            },
            {
                "label": "Unique Dates",
                "value": f"{summary.unique_dates:,}",
                "sub": range_label,
                "icon": "📅",
                "tone": "teal",
            },
            {
                "label": "Unique Items",
                "value": f"{summary.unique_items:,}",
                "sub": "Active menu SKUs",
                "icon": "🍽️",
                "tone": "slate",
            },
        ]
    )

    if df.empty or not {"Date", "Sales Value", "Weekday"}.issubset(df.columns):
        return

    render_section_header(
        "Sales Analytics",
        "Historical trends, weekday averages, category mix, and top-selling menu items.",
    )

    # Row 1: Historical sales trend + Weekday-wise sales comparison
    r1_col1, r1_col2 = st.columns([1.4, 1.0], gap="medium")

    with r1_col1:
        with st.container(border=True):
            daily = (
                df.groupby("Date", as_index=False)["Sales Value"]
                .sum()
                .sort_values("Date")
            )
            daily_fig = px.area(
                daily,
                x="Date",
                y="Sales Value",
                title="Historical Sales Trend",
                color_discrete_sequence=[COLOR_TEAL],
            )
            daily_fig.update_traces(
                fillcolor="rgba(13, 148, 136, 0.12)",
                line=dict(width=2.2),
            )
            apply_chart_theme(daily_fig, height=320)
            daily_fig.update_layout(
                xaxis_title="",
                yaxis_title="Sales Value (₹)",
                margin=dict(t=52, b=38, l=16, r=20),
            )
            st.plotly_chart(daily_fig, width="stretch")

    with r1_col2:
        with st.container(border=True):
            weekday_order = [
                "Monday",
                "Tuesday",
                "Wednesday",
                "Thursday",
                "Friday",
                "Saturday",
                "Sunday",
            ]
            wd_avg = (
                df.groupby(["Date", "Weekday"], as_index=False)["Sales Value"]
                .sum()
                .groupby("Weekday", as_index=False)["Sales Value"]
                .mean()
            )
            wd_avg["Weekday"] = pd.Categorical(
                wd_avg["Weekday"], categories=weekday_order, ordered=True
            )
            wd_avg = wd_avg.sort_values("Weekday")
            wd_avg["Day"] = wd_avg["Weekday"].astype(str).str[:3]

            wd_fig = px.bar(
                wd_avg,
                x="Day",
                y="Sales Value",
                title="Weekday-Wise Avg Daily Sales",
                text_auto=",.0f",
                color_discrete_sequence=[COLOR_NAVY],
                hover_data={"Weekday": True, "Day": False, "Sales Value": ":,.2f"},
            )
            wd_fig.update_traces(
                marker=dict(cornerradius=5),
                textposition="outside",
                cliponaxis=False,
                textfont=dict(size=10.5),
            )
            apply_chart_theme(wd_fig, height=320)
            wd_max = float(wd_avg["Sales Value"].max()) if not wd_avg.empty else 0.0
            wd_fig.update_layout(
                xaxis_title="",
                yaxis_title="Avg Sales / Day (₹)",
                yaxis=dict(range=[0, wd_max * 1.18] if wd_max > 0 else None),
                margin=dict(t=52, b=38, l=16, r=18),
            )
            st.plotly_chart(wd_fig, width="stretch")

    # Row 2: Category-wise sales distribution + Top-selling menu items
    r2_col1, r2_col2 = st.columns(2, gap="medium")

    with r2_col1:
        if "Category" in df.columns:
            with st.container(border=True):
                cat_df = (
                    df.groupby("Category", as_index=False)["Sales Value"]
                    .sum()
                    .sort_values("Sales Value", ascending=False)
                    .head(10)
                )
                cat_fig = px.bar(
                    cat_df,
                    x="Sales Value",
                    y="Category",
                    orientation="h",
                    title="Category-Wise Sales Distribution (Top 10)",
                    text_auto=",.0f",
                    color_discrete_sequence=[COLOR_TEAL],
                )
                cat_max = float(cat_df["Sales Value"].max()) if not cat_df.empty else 0.0
                apply_chart_theme(cat_fig, height=340)
                cat_fig.update_layout(
                    yaxis={"categoryorder": "total ascending", "showgrid": False, "automargin": True},
                    xaxis={
                        "showgrid": True,
                        "gridcolor": "#F1F5F9",
                        "range": [0, cat_max * 1.22] if cat_max > 0 else None,
                    },
                    yaxis_title="",
                    xaxis_title="Total Sales Value (₹)",
                    margin=dict(t=52, b=40, l=12, r=36),
                )
                cat_fig.update_traces(
                    marker=dict(cornerradius=4),
                    textposition="outside",
                    cliponaxis=False,
                    textfont=dict(size=10.5),
                )
                st.plotly_chart(cat_fig, width="stretch")

    with r2_col2:
        if {"Item Code", "Item Name", "Qty", "Sales Value"}.issubset(df.columns):
            with st.container(border=True):
                top_items = (
                    df.groupby(["Item Code", "Item Name"], as_index=False)
                    .agg(Total_Qty=("Qty", "sum"), Sales=("Sales Value", "sum"))
                    .sort_values("Sales", ascending=False)
                    .head(10)
                )
                top_items["Item"] = (
                    top_items["Item Name"].astype(str)
                    + " ("
                    + top_items["Item Code"].astype(str)
                    + ")"
                )
                items_max = float(top_items["Sales"].max()) if not top_items.empty else 0.0
                items_fig = px.bar(
                    top_items,
                    x="Sales",
                    y="Item",
                    orientation="h",
                    title="Top-Selling Menu Items (By Sales Value)",
                    text_auto=",.0f",
                    color_discrete_sequence=[COLOR_EMERALD],
                )
                apply_chart_theme(items_fig, height=340)
                items_fig.update_layout(
                    yaxis={"categoryorder": "total ascending", "showgrid": False, "automargin": True},
                    xaxis={
                        "showgrid": True,
                        "gridcolor": "#F1F5F9",
                        "range": [0, items_max * 1.22] if items_max > 0 else None,
                    },
                    yaxis_title="",
                    xaxis_title="Total Sales Value (₹)",
                    margin=dict(t=52, b=40, l=12, r=36),
                )
                items_fig.update_traces(
                    marker=dict(cornerradius=4),
                    textposition="outside",
                    cliponaxis=False,
                    textfont=dict(size=10.5),
                )
                st.plotly_chart(items_fig, width="stretch")


def _render_historical_sales_page(result: ValidationResult) -> None:
    """Render the redesigned Historical Sales explorer page."""
    df = result.cleaned_df

    render_page_header(
        title="Historical Sales",
        subtitle="Search and filter item-level sales across all imported dates.",
        badges=[
            (f"{len(df):,} records", "teal"),
            (f"{result.summary.unique_dates:,} dates", "neutral"),
        ],
    )

    with st.container(border=True):
        search_col, cat_col, day_col = st.columns([2.2, 1.2, 1.2])

        with search_col:
            search_query = st.text_input(
                "Search records",
                placeholder="Search by date, weekday, item code, item name, or category...",
                key="hist_search",
            )

        with cat_col:
            categories = (
                sorted(df["Category"].dropna().astype(str).unique().tolist())
                if "Category" in df.columns
                else []
            )
            selected_categories = st.multiselect(
                "Category",
                options=categories,
                key="hist_category_filter",
            )

        with day_col:
            weekdays = (
                sorted(df["Weekday"].dropna().astype(str).unique().tolist())
                if "Weekday" in df.columns
                else []
            )
            selected_weekdays = st.multiselect(
                "Weekday",
                options=weekdays,
                key="hist_weekday_filter",
            )

        filtered_df = _filter_dataframe(
            df=df,
            search_query=search_query,
            selected_categories=selected_categories,
            selected_weekdays=selected_weekdays,
        )

        filtered_qty = (
            float(pd.to_numeric(filtered_df["Qty"], errors="coerce").sum())
            if "Qty" in filtered_df.columns
            else 0.0
        )
        filtered_sales = (
            float(pd.to_numeric(filtered_df["Sales Value"], errors="coerce").sum())
            if "Sales Value" in filtered_df.columns
            else 0.0
        )

        render_meta_bar(
            left_html=(
                f"Showing <strong>{len(filtered_df):,}</strong> of "
                f"<strong>{len(df):,}</strong> record(s)"
            ),
            right_html=(
                f"Filtered Qty: <code>{filtered_qty:,.0f}</code> &nbsp;·&nbsp; "
                f"Filtered Sales: <code>{format_inr(filtered_sales)}</code>"
            ),
        )

        hist_col_config: dict[str, object] = {
            "Item Code": st.column_config.TextColumn("Item Code", width="small"),
            "Item Name": st.column_config.TextColumn("Item Name", width="large"),
            "Category": st.column_config.TextColumn("Category", width="medium"),
            "Weekday": st.column_config.TextColumn("Weekday", width="small"),
            "Qty": st.column_config.NumberColumn("Qty", format="%,.0f"),
            "Sales Value": st.column_config.NumberColumn("Sales Value", format="₹%,.2f"),
        }

        st.dataframe(
            filtered_df,
            column_config=hist_col_config,
            hide_index=True,
            width="stretch",
            height=520,
        )


def _render_validation_page(loaded: LoadedSalesData, result: ValidationResult) -> None:
    """Render the redesigned Data Validation page with all Phase 1 checks preserved."""
    summary = result.summary
    if result.is_valid and not result.warnings:
        status_badge = ("✓ All Checks Passed", "emerald")
    elif result.is_valid:
        status_badge = (f"! {len(result.warnings)} Warning(s)", "amber")
    else:
        status_badge = (f"✕ {len(result.errors)} Error(s)", "amber")

    short_name = loaded.source_name.replace("\\", "/").split("/")[-1]
    render_page_header(
        title="Data Validation",
        subtitle=f"Schema and quality checks for {loaded.worksheet_name} (read-only import).",
        badges=[(short_name, "neutral"), status_badge],
    )

    render_kpi_cards(
        [
            {
                "label": "Total Records",
                "value": f"{summary.total_records:,}",
                "sub": "Non-empty rows imported",
                "icon": "🧾",
                "tone": "navy",
            },
            {
                "label": "Unique Dates",
                "value": f"{summary.unique_dates:,}",
                "sub": "Distinct report dates",
                "icon": "📅",
                "tone": "teal",
            },
            {
                "label": "Unique Items",
                "value": f"{summary.unique_items:,}",
                "sub": "Distinct item codes",
                "icon": "🍽️",
                "tone": "slate",
            },
            {
                "label": "Total Sales Value",
                "value": format_inr(summary.total_sales_value),
                "sub": "Sum of validated sales",
                "icon": "💰",
                "tone": "emerald",
            },
        ]
    )

    render_section_header(
        "Validation Checks",
        "Inspect column diagnostics and any flagged quality issues below.",
    )

    if result.is_valid and not result.warnings:
        st.success("All required columns passed validation with no issues.")
    elif result.is_valid:
        st.warning(
            f"Validation passed with {len(result.warnings)} warning(s). "
            "Review the details below."
        )
    else:
        st.error(
            f"Validation failed with {len(result.errors)} error(s) "
            f"and {len(result.warnings)} warning(s)."
        )

    if result.errors:
        with st.expander("Validation Errors", expanded=True):
            for err in result.errors:
                st.markdown(f"- {err}")

    if result.warnings:
        with st.expander("Validation Warnings", expanded=False):
            for warn in result.warnings:
                st.markdown(f"- {warn}")

    with st.expander("Column-by-Column Validation Report", expanded=True):
        st.dataframe(result.column_report, hide_index=True, width="stretch")


def _render_upcoming_production_page() -> None:
    """Render an honest placeholder for the upcoming Production Planning module."""
    render_page_header(
        title="Production Planning",
        subtitle="Future module for kitchen batch planning and downstream execution.",
        badges=[("Upcoming Module", "amber")],
    )
    st.markdown(
        compact_html(
            '<div class="om-upcoming-card">'
            '<span class="om-pill om-pill-amber">Roadmap · Not Yet Implemented</span>'
            '<h3>Production Planning Module</h3>'
            '<p>This workspace is reserved for a future phase. You can currently adjust '
            'per-item <strong>Recommended Production Qty</strong> directly inside the '
            '<strong>Sales Prediction</strong> page.</p>'
            '<p style="font-size:0.8rem;color:#8795A8;margin-bottom:0;">'
            'Recipe, inventory, and purchase modules are intentionally excluded from this release.'
            '</p>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


def main() -> None:
    """Run the redesigned Old Mirchi Streamlit application."""
    st.set_page_config(
        page_title="Old Mirchi — Restaurant Intelligence",
        page_icon="🌿",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    inject_saas_theme()

    with st.sidebar:
        render_sidebar_brand()

        if "app_navigation_page" not in st.session_state:
            st.session_state["app_navigation_page"] = NAV_DASHBOARD

        st.markdown('<div class="om-nav-label">Navigation</div>', unsafe_allow_html=True)
        nav_items = [
            (NAV_DASHBOARD, "nav_btn_dashboard"),
            (NAV_HISTORICAL, "nav_btn_historical"),
            (NAV_PREDICTION, "nav_btn_prediction"),
            (NAV_VALIDATION, "nav_btn_validation"),
            (NAV_PRODUCTION, "nav_btn_production"),
        ]
        for label, key in nav_items:
            is_active = st.session_state["app_navigation_page"] == label
            if st.button(
                label,
                key=key,
                type="primary" if is_active else "secondary",
                width="stretch",
            ):
                st.session_state["app_navigation_page"] = label
                st.rerun()

        selected_page = st.session_state["app_navigation_page"]

        st.markdown('<div class="om-sidebar-divider"></div>', unsafe_allow_html=True)
        st.markdown('<div class="om-nav-label">Data Source</div>', unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(
                compact_html(
                    '<div class="om-upload-header">'
                    '<span class="om-upload-title">Upload Workbook</span>'
                    '<span class="om-upload-badge">.xlsx</span>'
                    '</div>'
                ),
                unsafe_allow_html=True,
            )
            uploaded_file = st.file_uploader(
                f"Upload {DEFAULT_EXCEL_FILENAME}",
                type=["xlsx"],
                label_visibility="collapsed",
                help=(
                    "Leave empty to use "
                    f"'{DEFAULT_EXCEL_PATH.name}' from the 'data/' folder. "
                    "Always opened in read-only mode."
                ),
            )

    try:
        if uploaded_file is not None:
            file_bytes = BytesIO(uploaded_file.getvalue())
            loaded: LoadedSalesData = load_master_sales_data(
                source=file_bytes,
                worksheet_name=WORKSHEET_NAME,
                source_name=uploaded_file.name,
            )
        else:
            loaded = load_master_sales_data(
                source=DEFAULT_EXCEL_PATH,
                worksheet_name=WORKSHEET_NAME,
            )
    except DataLoadError as exc:
        render_page_header(
            title="Old Mirchi — Restaurant Intelligence",
            subtitle="Connect your master sales workbook to begin.",
            badges=[("Data Missing", "amber")],
        )
        st.warning(str(exc))
        st.info(
            f"Place `{DEFAULT_EXCEL_FILENAME}` inside `data/` or upload it from "
            "the sidebar. The original workbook is never modified."
        )
        return

    with st.sidebar:
        short_source = loaded.source_name.replace("\\", "/").split("/")[-1]
        render_workbook_connection_card(
            filename=short_source,
            worksheet_name=loaded.worksheet_name,
            record_count=len(loaded.dataframe),
        )

    result = validate_sales_data(loaded.dataframe)

    if selected_page == NAV_DASHBOARD:
        _render_dashboard_page(loaded, result)
    elif selected_page == NAV_HISTORICAL:
        _render_historical_sales_page(result)
    elif selected_page == NAV_PREDICTION:
        if not result.is_valid:
            render_page_header(
                title="Sales Prediction",
                subtitle="Resolve data validation errors before running predictions.",
                badges=[("Validation Required", "amber")],
            )
            st.error(
                "Data validation failed. Please review errors on the "
                "**Data Validation** page."
            )
            return
        render_sales_prediction_page(result.cleaned_df)
    elif selected_page == NAV_VALIDATION:
        _render_validation_page(loaded, result)
    elif selected_page == NAV_PRODUCTION:
        if not result.is_valid:
            render_page_header(
                title="Production Planning",
                subtitle="Resolve data validation errors before planning production.",
                badges=[("Validation Required", "amber")],
            )
            st.error(
                "Data validation failed. Please review errors on the "
                "**Data Validation** page."
            )
            return
        render_production_planning_page(result.cleaned_df)


if __name__ == "__main__":
    main()
