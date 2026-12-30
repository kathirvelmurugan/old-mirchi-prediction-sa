"""Streamlit UI page for Phase 2: Old Mirchi Sales Prediction Engine.

Redesigned for a modern light-theme Restaurant BI SaaS experience.
All prediction calculations, missing-vs-zero handling, pricing logic,
session-state overrides, and Reset to Predicted behaviour remain unchanged.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.config import DEFAULT_DEMAND_TOP_N, LOOKBACK_REPORT_COUNT, PREDICTION_WEEKDAYS
from src.predictor import (
    PRICING_METHODOLOGY_DOC,
    PredictionResult,
    generate_sales_prediction,
    suggest_next_target_date,
)
from html import escape

from src.ui_theme import (
    COLOR_NAVY,
    COLOR_SLATE,
    COLOR_TEAL,
    apply_chart_theme,
    format_inr,
    render_kpi_cards,
    render_meta_bar,
    render_page_header,
    render_section_header,
)


def _render_analytics_section(result: PredictionResult) -> None:
    """Render historical comparison charts, category breakdown, and demand rankings."""
    render_section_header(
        "Analytics & Demand Insights",
        "Historical weekday performance compared with the forecast target.",
    )

    tab_overview, tab_categories, tab_demand = st.tabs(
        [
            "📈 Historical Comparison",
            "🏷️ Category & Trend",
            "🔥 High / Low Demand",
        ]
    )

    target_label = f"{result.target_date.isoformat()} (Pred)"
    daily_df = result.daily_history_df.copy()

    qty_dates = daily_df["Date"].tolist() + [target_label]
    qty_values = daily_df["Total Qty"].tolist() + [float(result.total_predicted_qty)]
    qty_types = ["Historical"] * len(daily_df) + ["Predicted"]
    sales_values = daily_df["Total Sales Value"].tolist() + [
        float(result.total_predicted_sales)
    ]

    with tab_overview:
        chart_col1, chart_col2 = st.columns(2, gap="medium")

        with chart_col1:
            with st.container(border=True):
                qty_fig = go.Figure()
                for series_type, color in [
                    ("Historical", COLOR_NAVY),
                    ("Predicted", COLOR_TEAL),
                ]:
                    x_vals = [d for d, t in zip(qty_dates, qty_types) if t == series_type]
                    y_vals = [v for v, t in zip(qty_values, qty_types) if t == series_type]
                    qty_fig.add_trace(
                        go.Bar(
                            x=x_vals,
                            y=y_vals,
                            name=series_type,
                            marker=dict(color=color, cornerradius=5),
                            text=[f"{v:,.0f}" for v in y_vals],
                            textposition="outside",
                            cliponaxis=False,
                            textfont=dict(size=10.5, color=COLOR_SLATE),
                        )
                    )
                apply_chart_theme(qty_fig, height=340)
                qty_max = max(qty_values) if qty_values else 0.0
                qty_fig.update_layout(
                    title=f"Quantity — Last {len(result.selected_dates)} {result.weekday}s vs Predicted",
                    xaxis_title="",
                    yaxis_title="Portions",
                    yaxis=dict(range=[0, qty_max * 1.18] if qty_max > 0 else None),
                    barmode="group",
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                )
                st.plotly_chart(qty_fig, width="stretch")

        with chart_col2:
            with st.container(border=True):
                sales_fig = go.Figure()
                for series_type, color in [
                    ("Historical", "#475569"),
                    ("Predicted", "#059669"),
                ]:
                    x_vals = [d for d, t in zip(qty_dates, qty_types) if t == series_type]
                    y_vals = [v for v, t in zip(sales_values, qty_types) if t == series_type]
                    sales_fig.add_trace(
                        go.Bar(
                            x=x_vals,
                            y=y_vals,
                            name=series_type,
                            marker=dict(color=color, cornerradius=5),
                            text=[f"{v:,.0f}" for v in y_vals],
                            textposition="outside",
                            cliponaxis=False,
                            textfont=dict(size=10.5, color=COLOR_SLATE),
                        )
                    )
                apply_chart_theme(sales_fig, height=340)
                sales_max = max(sales_values) if sales_values else 0.0
                sales_fig.update_layout(
                    title=f"Sales Value — Last {len(result.selected_dates)} {result.weekday}s vs Predicted",
                    xaxis_title="",
                    yaxis_title="Sales Value (₹)",
                    yaxis=dict(range=[0, sales_max * 1.18] if sales_max > 0 else None),
                    barmode="group",
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                )
                st.plotly_chart(sales_fig, width="stretch")

    with tab_categories:
        sub_col1, sub_col2 = st.columns(2, gap="medium")

        with sub_col1:
            with st.container(border=True):
                cat_plot_df = result.category_summary_df.head(12)
                cat_max = (
                    float(cat_plot_df["Predicted Sales Value"].max())
                    if not cat_plot_df.empty
                    else 0.0
                )
                cat_fig = px.bar(
                    cat_plot_df,
                    x="Predicted Sales Value",
                    y="Category",
                    orientation="h",
                    title="Predicted Sales Value by Category",
                    text_auto=",.0f",
                    color_discrete_sequence=[COLOR_TEAL],
                )
                apply_chart_theme(cat_fig, height=360)
                cat_fig.update_layout(
                    yaxis={"categoryorder": "total ascending", "showgrid": False, "automargin": True},
                    xaxis={
                        "showgrid": True,
                        "gridcolor": "#F1F5F9",
                        "range": [0, cat_max * 1.22] if cat_max > 0 else None,
                    },
                    yaxis_title="",
                    xaxis_title="Predicted Sales Value (₹)",
                    margin=dict(t=52, b=40, l=12, r=36),
                )
                cat_fig.update_traces(
                    marker=dict(cornerradius=4),
                    textposition="outside",
                    cliponaxis=False,
                    textfont=dict(size=10.5),
                )
                st.plotly_chart(cat_fig, width="stretch")

        with sub_col2:
            with st.container(border=True):
                date_labels = [d.isoformat() for d in result.selected_dates]
                top_codes = result.high_demand_df["Item Code"].head(5).tolist()
                trend_source = result.predictions_df[
                    result.predictions_df["Item Code"].isin(top_codes)
                ].copy()
                if not trend_source.empty and date_labels:
                    melted = trend_source.melt(
                        id_vars=["Item Code", "Item Name"],
                        value_vars=date_labels,
                        var_name="Date",
                        value_name="Qty",
                    )
                    melted["Item"] = melted["Item Code"] + " · " + melted["Item Name"]
                    trend_fig = px.line(
                        melted,
                        x="Date",
                        y="Qty",
                        color="Item",
                        markers=True,
                        title="Top 5 Items — Historical Quantity Trend",
                        color_discrete_sequence=[
                            COLOR_TEAL,
                            COLOR_NAVY,
                            "#059669",
                            "#D97706",
                            "#64748B",
                        ],
                    )
                    apply_chart_theme(trend_fig, height=360)
                    trend_fig.update_layout(
                        xaxis_title="",
                        yaxis_title="Qty Sold",
                        legend=dict(
                            orientation="h",
                            yanchor="top",
                            y=-0.22,
                            xanchor="left",
                            x=0,
                            font=dict(size=10),
                        ),
                        margin=dict(t=56, b=88, l=44, r=20),
                    )
                    st.plotly_chart(trend_fig, width="stretch")

    with tab_demand:
        col_high, col_low = st.columns(2, gap="medium")

        demand_col_config = {
            "Average Qty": st.column_config.NumberColumn("Avg Qty", format="%.2f"),
            "Predicted Qty": st.column_config.NumberColumn("Pred Qty", format="%d"),
            "Predicted Sales Value": st.column_config.NumberColumn(
                "Pred Sales", format="%,.2f"
            ),
        }

        with col_high:
            with st.container(border=True):
                st.markdown(f"**High-Demand Items** (Top {len(result.high_demand_df)})")
                st.dataframe(
                    result.high_demand_df,
                    column_config=demand_col_config,
                    hide_index=True,
                    width="stretch",
                )

        with col_low:
            with st.container(border=True):
                st.markdown(f"**Low-Demand Items** (Bottom {len(result.low_demand_df)})")
                st.dataframe(
                    result.low_demand_df,
                    column_config=demand_col_config,
                    hide_index=True,
                    width="stretch",
                )


def _get_production_override_map(
    state_key: str,
    predictions_df: pd.DataFrame,
) -> dict[str, int]:
    """Retrieve or initialize manager production quantity overrides per Item Code."""
    if state_key not in st.session_state:
        st.session_state[state_key] = {
            str(code): int(qty)
            for code, qty in zip(
                predictions_df["Item Code"],
                predictions_df["Predicted Qty"],
            )
        }
    return st.session_state[state_key]


def _render_prediction_table_with_editor(result: PredictionResult) -> None:
    """Display all 5 historical quantities, averages, predictions, and editable production plan."""
    render_section_header(
        "Item-Level Prediction & Production Plan",
        "Adjust Recommended Production Qty independently from predicted sales. Blank = missing report; 0 = genuine zero sales.",
    )

    state_key = f"prod_overrides::{result.weekday}::{result.target_date.isoformat()}"
    overrides = _get_production_override_map(state_key, result.predictions_df)

    with st.container(border=True):
        filter_col1, filter_col2, filter_col3, reset_col = st.columns(
            [2.2, 1.3, 1.3, 1.1]
        )

        with filter_col1:
            search_query = st.text_input(
                "Search items",
                placeholder="Item code, item name, or category...",
                key="pred_search",
            )
        with filter_col2:
            categories = sorted(
                result.predictions_df["Category"].dropna().astype(str).unique().tolist()
            )
            selected_categories = st.multiselect(
                "Category",
                options=categories,
                key="pred_category_filter",
            )
        with filter_col3:
            status_options = sorted(
                result.predictions_df["Data Status"].dropna().astype(str).unique().tolist()
            )
            selected_statuses = st.multiselect(
                "Data Status",
                options=status_options,
                key="pred_status_filter",
            )
        with reset_col:
            st.markdown(
                "<div style='height: 28px;'></div>", unsafe_allow_html=True
            )
            if st.button("Reset to Predicted", width="stretch"):
                st.session_state[state_key] = {
                    str(code): int(qty)
                    for code, qty in zip(
                        result.predictions_df["Item Code"],
                        result.predictions_df["Predicted Qty"],
                    )
                }
                st.rerun()

        # Build full working table with separate Recommended Production Qty
        table_df = result.predictions_df.copy()
        table_df["Recommended Production Qty"] = table_df["Item Code"].map(
            lambda code: int(overrides.get(str(code), 0))
        )
        table_df["Production Variance"] = (
            table_df["Recommended Production Qty"] - table_df["Predicted Qty"]
        )

        # Apply view filters
        view_df = table_df
        if selected_categories:
            view_df = view_df[view_df["Category"].isin(selected_categories)]
        if selected_statuses:
            view_df = view_df[view_df["Data Status"].isin(selected_statuses)]
        if search_query.strip():
            q = search_query.strip()
            text_cols = (
                view_df[["Item Code", "Item Name", "Category"]]
                .astype("string")
                .fillna("")
            )
            mask = text_cols.apply(
                lambda col: col.str.contains(q, case=False, regex=False)
            ).any(axis=1)
            view_df = view_df[mask]

        # Format read-only historical date columns so missing reports display as '—' (never 'None')
        date_labels = [d.isoformat() for d in result.selected_dates]
        editor_df = view_df.copy()
        for d_label in date_labels:
            editor_df[d_label] = editor_df[d_label].apply(
                lambda v: "—" if pd.isna(v) else f"{v:,.0f}"
            )

        display_cols = (
            ["Item Code", "Item Name", "Category"]
            + date_labels
            + [
                "Reports Present",
                "Missing Reports",
                "Zero-Sales Count",
                "Data Status",
                "Average Qty",
                "Predicted Qty",
                "Recommended Production Qty",
                "Production Variance",
                "Unit Price",
                "Price Source",
                "Predicted Sales Value",
            ]
        )

        # Only Recommended Production Qty is editable
        disabled_cols = [
            col for col in display_cols if col != "Recommended Production Qty"
        ]

        column_config: dict[str, object] = {
            "Item Code": st.column_config.TextColumn("Code", width="small"),
            "Item Name": st.column_config.TextColumn("Item Name", width="large"),
            "Category": st.column_config.TextColumn("Category", width="medium"),
            "Reports Present": st.column_config.TextColumn("Reports", width="small"),
            "Missing Reports": st.column_config.NumberColumn("Missing", format="%d", width="small"),
            "Zero-Sales Count": st.column_config.NumberColumn("Zero Sales", format="%d", width="small"),
            "Data Status": st.column_config.TextColumn("Status", width="medium"),
            "Average Qty": st.column_config.NumberColumn("Avg Qty", format="%.2f", width="small"),
            "Predicted Qty": st.column_config.NumberColumn(
                "Pred. Qty (Forecast)",
                help="Calculated baseline forecast (rounded whole portions, read-only).",
                format="%,d",
                width="small",
            ),
            "Recommended Production Qty": st.column_config.NumberColumn(
                "✎ Rec. Prod. Qty",
                help="EDITABLE: Adjust recommended kitchen production independently from predicted sales.",
                min_value=0,
                step=1,
                format="%,d",
                width="medium",
            ),
            "Production Variance": st.column_config.NumberColumn(
                "Variance",
                help="Recommended Production Qty minus Predicted Qty.",
                format="%+,d",
                width="small",
            ),
            "Unit Price": st.column_config.NumberColumn("Unit Price", format="₹%,.2f", width="small"),
            "Price Source": st.column_config.TextColumn("Price Source", width="medium"),
            "Predicted Sales Value": st.column_config.NumberColumn(
                "Pred. Sales Value", format="₹%,.2f", width="medium"
            ),
        }
        for d_label in date_labels:
            column_config[d_label] = st.column_config.TextColumn(
                d_label,
                help=f"Historical Qty on {d_label}. '—' = Missing Report (excluded from avg); '0' = Genuine Zero-Sales.",
                width="small",
            )

        st.caption(
            f"Showing **{len(view_df):,}** of **{len(table_df):,}** forecasted items  ·  "
            "`—` Missing report  ·  `0` Genuine zero sales  ·  "
            "**✎ Rec. Prod. Qty** is editable (scroll horizontally for all columns)"
        )

        edited_df = st.data_editor(
            editor_df[display_cols],
            column_config=column_config,
            disabled=disabled_cols,
            hide_index=True,
            width="stretch",
            key=f"editor::{state_key}",
        )

        # Persist edits back to session_state without altering Predicted Qty or Sales Value
        changed = False
        for code, rec_qty in zip(
            edited_df["Item Code"], edited_df["Recommended Production Qty"]
        ):
            clean_qty = 0 if pd.isna(rec_qty) else max(0, int(rec_qty))
            code_str = str(code)
            if overrides.get(code_str) != clean_qty:
                overrides[code_str] = clean_qty
                changed = True

        if changed:
            st.session_state[state_key] = overrides

    total_recommended = int(
        sum(
            overrides.get(str(code), int(pred))
            for code, pred in zip(
                result.predictions_df["Item Code"],
                result.predictions_df["Predicted Qty"],
            )
        )
    )
    net_adjustment = total_recommended - result.total_predicted_qty

    render_kpi_cards(
        [
            {
                "label": "Total Predicted Sales Qty",
                "value": f"{result.total_predicted_qty:,}",
                "sub": "Baseline forecast portions",
                "icon": "📊",
                "tone": "navy",
            },
            {
                "label": "Recommended Production Qty",
                "value": f"{total_recommended:,}",
                "sub": (
                    f"{net_adjustment:+,} portions vs forecast"
                    if net_adjustment != 0
                    else "Matches forecast baseline"
                ),
                "sub_tone": "warn" if net_adjustment != 0 else "pos",
                "icon": "🍳",
                "tone": "teal",
            },
            {
                "label": "Predicted Sales Value",
                "value": format_inr(result.total_predicted_sales),
                "sub": "Unchanged by production edits",
                "icon": "💰",
                "tone": "emerald",
            },
        ]
    )


def render_sales_prediction_page(validated_df: pd.DataFrame) -> None:
    """Render the redesigned Phase 2 Sales Prediction page."""
    # Pre-initialize target date before header so the selected date pill is accurate
    last_wd_key = "_pred_last_weekday"
    target_date_key = "pred_target_date"
    current_wd = st.session_state.get("pred_weekday", list(PREDICTION_WEEKDAYS)[0])
    if (
        st.session_state.get(last_wd_key) != current_wd
        or target_date_key not in st.session_state
    ):
        st.session_state[target_date_key] = suggest_next_target_date(
            validated_df, current_wd
        )
        st.session_state[last_wd_key] = current_wd

    # A. Page header (title, short subtitle, selected date pill)
    preview_date = st.session_state[target_date_key]
    render_page_header(
        title="Sales Prediction",
        subtitle="Item-level demand forecast based on the latest five historical weekday reports.",
        badges=[
            (f"📅 {current_wd}, {preview_date.isoformat()}", "teal"),
            ("Read-Only Data", "neutral"),
        ],
    )

    # B. Prediction controls (compact aligned card)
    with st.container(border=True):
        ctrl_col1, ctrl_col2, ctrl_col3, ctrl_col4 = st.columns([1.2, 1.2, 1.1, 1.0])

        with ctrl_col1:
            selected_weekday = st.selectbox(
                "Target Weekday",
                options=list(PREDICTION_WEEKDAYS),
                index=0,
                key="pred_weekday",
            )

        # Auto-suggest the next matching weekday date when weekday selection changes
        if st.session_state.get(last_wd_key) != selected_weekday:
            st.session_state[target_date_key] = suggest_next_target_date(
                validated_df, selected_weekday
            )
            st.session_state[last_wd_key] = selected_weekday

        with ctrl_col2:
            target_date = st.date_input(
                "Target Prediction Date",
                key=target_date_key,
                help="Only historical reports strictly before this date are used.",
            )

        with ctrl_col3:
            st.markdown(
                "<div style='font-size:0.875rem;font-weight:400;color:#0F1F3D;margin-bottom:0.35rem;'>Historical Reports</div>"
                f"<div class='om-readonly-stat'><span>{LOOKBACK_REPORT_COUNT} reports</span>"
                "<span class='sub'>Strict lookback</span></div>",
                unsafe_allow_html=True,
            )

        with ctrl_col4:
            top_n = st.number_input(
                "High / Low Rank Count",
                min_value=5,
                max_value=50,
                value=DEFAULT_DEMAND_TOP_N,
                step=1,
            )

    try:
        result = generate_sales_prediction(
            df=validated_df,
            weekday=selected_weekday,
            target_date=target_date,
            lookback_count=LOOKBACK_REPORT_COUNT,
            top_n=int(top_n),
        )
    except ValueError as exc:
        st.error(str(exc))
        return

    # Compact historical report window strip (single-line safe HTML)
    dates_html = " ".join(
        f"<code>{escape(d.isoformat())}</code>" for d in result.selected_dates
    )
    render_meta_bar(
        left_html=(
            f"<strong>Historical Window ({len(result.selected_dates)} "
            f"{escape(result.weekday)} reports):</strong> {dates_html}"
        ),
        right_html=f"Strictly before <code>{escape(result.target_date.isoformat())}</code>",
    )

    for warning_msg in result.warnings:
        st.warning(warning_msg)

    # C. KPI cards
    render_kpi_cards(
        [
            {
                "label": "Items Forecasted",
                "value": f"{result.total_items:,}",
                "sub": "Matched by Item Code",
                "icon": "🍽️",
                "tone": "navy",
            },
            {
                "label": "Predicted Total Qty",
                "value": f"{result.total_predicted_qty:,}",
                "sub": "Rounded whole portions",
                "icon": "📦",
                "tone": "teal",
            },
            {
                "label": "Predicted Sales Value",
                "value": format_inr(result.total_predicted_sales),
                "sub": "Weighted avg unit pricing",
                "icon": "💰",
                "tone": "emerald",
            },
            {
                "label": "Items w/ Missing Reports",
                "value": f"{result.items_with_missing_reports:,}",
                "sub": "Excluded from avg qty",
                "sub_tone": "warn" if result.items_with_missing_reports > 0 else "",
                "icon": "⚠️",
                "tone": "amber",
            },
            {
                "label": "Items w/ Zero Sales",
                "value": f"{result.items_with_zero_sales:,}",
                "sub": "Explicit Qty = 0 records",
                "icon": "0️⃣",
                "tone": "slate",
            },
        ]
    )

    # D. Analytics
    _render_analytics_section(result)

    # E. Item-level Prediction and Production Plan
    _render_prediction_table_with_editor(result)

    # Collapsed technical methodology
    with st.expander("Methodology & Pricing Logic", expanded=False):
        st.markdown(PRICING_METHODOLOGY_DOC)
