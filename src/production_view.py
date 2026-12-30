"""Streamlit UI page for Phase 3: Stock-Aware Production Planning.

Reuses the existing Phase 2 prediction engine (``src.predictor``) directly
without duplicating any forecast calculations. Stock entries and manual
approvals are stored strictly in Streamlit session state — separate from
both the Sales Prediction page and the original Excel workbook.
"""

from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from src.config import LOOKBACK_REPORT_COUNT, PREDICTION_WEEKDAYS
from src.predictor import generate_sales_prediction, suggest_next_target_date
from src.production_planner import (
    ALL_STOCK_STATUSES,
    MODE_FORECAST_ONLY,
    MODE_STOCK_ADJUSTED,
    PRODUCTION_MODES,
    STOCK_STATUS_EXCESS,
    STOCK_STATUS_NO_STOCK,
    STOCK_STATUS_NOT_ENTERED,
    STOCK_STATUS_PARTIAL,
    STOCK_STATUS_SUFFICIENT,
    ProductionPlanResult,
    build_production_plan,
    export_production_plan_to_excel,
)
from src.ui_theme import (
    compact_html,
    render_kpi_cards,
    render_meta_bar,
    render_page_header,
    render_section_header,
)


def _format_status_badge(status: str) -> str:
    """Return a clean, readable status label with semantic visual marker."""
    markers = {
        STOCK_STATUS_NOT_ENTERED: "○ Stock Not Entered",
        STOCK_STATUS_NO_STOCK: "● No Stock",
        STOCK_STATUS_PARTIAL: "◐ Partial Stock",
        STOCK_STATUS_SUFFICIENT: "✔ Sufficient Stock",
        STOCK_STATUS_EXCESS: "▲ Excess Stock",
    }
    return markers.get(status, status)


def _render_stock_status_strip(result: ProductionPlanResult) -> None:
    """Display compact counts for each stock status category."""
    badge_styles = {
        STOCK_STATUS_NOT_ENTERED: ("#F1F5F9", "#475569", "#CBD5E1"),
        STOCK_STATUS_NO_STOCK: ("#FEF2F2", "#B91C1C", "#FECACA"),
        STOCK_STATUS_PARTIAL: ("#FFFBEB", "#B45309", "#FDE68A"),
        STOCK_STATUS_SUFFICIENT: ("#ECFDF5", "#047857", "#A7F3D0"),
        STOCK_STATUS_EXCESS: ("#EFF6FF", "#1D4ED8", "#BFDBFE"),
    }
    pills = []
    for status in ALL_STOCK_STATUSES:
        count = result.stock_status_counts.get(status, 0)
        bg, fg, border = badge_styles[status]
        pills.append(
            f'<span style="display:inline-flex;align-items:center;gap:0.35rem;'
            f'background:{bg};color:{fg};border:1px solid {border};'
            f'border-radius:999px;padding:0.22rem 0.65rem;font-size:0.73rem;font-weight:600;">'
            f'{escape(status)}: <strong>{count:,}</strong></span>'
        )
    st.markdown(
        compact_html(
            '<div style="display:flex;flex-wrap:wrap;gap:0.45rem;margin:0.15rem 0 0.7rem 0;">'
            f'{"".join(pills)}</div>'
        ),
        unsafe_allow_html=True,
    )


def _render_editable_stock_table(
    predictions_df: pd.DataFrame,
    mode: str,
    weekday: str,
    target_date,
    stock_state_key: str,
    approved_state_key: str,
) -> ProductionPlanResult:
    """Render the item-level editable stock & production approval table."""
    stock_entries: dict[str, int | None] = st.session_state.setdefault(
        stock_state_key, {}
    )
    approved_overrides: dict[str, int] = st.session_state.setdefault(
        approved_state_key, {}
    )

    plan_result = build_production_plan(
        predictions_df=predictions_df,
        mode=mode,
        stock_entries=stock_entries,
        approved_overrides=approved_overrides,
        target_date=target_date,
        weekday=weekday,
    )

    render_section_header(
        "Item-Level Stock Entry & Production Approval",
        "Check 'Stock Confirmed' or enter a prepared stock quantity to distinguish confirmed zero from unentered stock. Edit 'Final Approved Qty' for manual overrides.",
    )

    _render_stock_status_strip(plan_result)

    with st.container(border=True):
        f1, f2, f3, a1, a2 = st.columns([2.0, 1.2, 1.2, 1.2, 1.2])
        with f1:
            search_query = st.text_input(
                "Search items",
                placeholder="Item code, item name, or category...",
                key="pp_search",
            )
        with f2:
            categories = sorted(
                plan_result.plan_df["Category"].dropna().astype(str).unique().tolist()
            )
            selected_categories = st.multiselect(
                "Category",
                options=categories,
                key="pp_category_filter",
            )
        with f3:
            selected_statuses = st.multiselect(
                "Stock Status",
                options=list(ALL_STOCK_STATUSES),
                key="pp_status_filter",
            )
        with a1:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            if st.button("Confirm Unentered as 0", width="stretch"):
                for code in plan_result.plan_df["Item Code"]:
                    code_str = str(code)
                    if stock_entries.get(code_str) is None:
                        stock_entries[code_str] = 0
                st.session_state[stock_state_key] = stock_entries
                st.rerun()
        with a2:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            if st.button("Reset Approved", width="stretch"):
                st.session_state[approved_state_key] = {}
                st.rerun()

        view_df = plan_result.plan_df.copy()
        if selected_categories:
            view_df = view_df[view_df["Category"].isin(selected_categories)]
        if selected_statuses:
            view_df = view_df[view_df["Stock Status"].isin(selected_statuses)]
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

        view_df["Status Badge"] = view_df["Stock Status"].map(_format_status_badge)

        display_cols = [
            "Item Code",
            "Item Name",
            "Category",
            "Predicted Qty",
            "Stock Entered",
            "Stock Confirmation Status",
            "Existing Usable Prepared Stock",
            "Status Badge",
            "Recommendation Basis",
            "Additional Production Required",
            "Recommended Production Qty",
            "Final Approved Production Qty",
            "Variance",
        ]
        editable_cols = {
            "Stock Entered",
            "Existing Usable Prepared Stock",
            "Final Approved Production Qty",
        }
        disabled_cols = [col for col in display_cols if col not in editable_cols]

        column_config = {
            "Item Code": st.column_config.TextColumn("Code", width="small"),
            "Item Name": st.column_config.TextColumn("Item Name", width="large"),
            "Category": st.column_config.TextColumn("Category", width="medium"),
            "Predicted Qty": st.column_config.NumberColumn(
                "Predicted Qty",
                help="Demand forecast from the Sales Prediction Engine (read-only).",
                format="%,d",
                width="small",
            ),
            "Stock Entered": st.column_config.CheckboxColumn(
                "Stock Confirmed",
                help="Check to confirm stock is entered (distinguishes confirmed 0 from unentered).",
                width="small",
            ),
            "Existing Usable Prepared Stock": st.column_config.NumberColumn(
                "✎ Prepared Stock",
                help="EDITABLE: Enter existing usable prepared stock (non-negative whole number).",
                min_value=0,
                step=1,
                format="%,d",
                width="small",
            ),
            "Status Badge": st.column_config.TextColumn("Stock Status", width="medium"),
            "Stock Confirmation Status": st.column_config.TextColumn(
                "Confirmation",
                help="Confirmed = explicitly entered/verified by manager. Unconfirmed = not yet entered (never assumed zero).",
                width="small",
            ),
            "Recommendation Basis": st.column_config.TextColumn(
                "Rec. Basis",
                help="Identifies whether this recommendation uses confirmed stock or provisional unconfirmed stock.",
                width="medium",
            ),
            "Additional Production Required": st.column_config.NumberColumn(
                "Addl. Prod. Req.",
                help="Forecast Only: Predicted Qty. Stock Adjusted: max(0, Predicted Qty - Prepared Stock).",
                format="%,d",
                width="small",
            ),
            "Recommended Production Qty": st.column_config.NumberColumn(
                "Rec. Prod. Qty",
                help="System recommended production quantity based on selected mode.",
                format="%,d",
                width="small",
            ),
            "Final Approved Production Qty": st.column_config.NumberColumn(
                "✎ Final Approved Qty",
                help="EDITABLE: Manager manual override for final kitchen preparation.",
                min_value=0,
                step=1,
                format="%,d",
                width="medium",
            ),
            "Variance": st.column_config.NumberColumn(
                "Override Δ",
                help="Final Approved Qty minus Recommended Production Qty.",
                format="%+,d",
                width="small",
            ),
        }

        st.caption(
            f"Showing **{len(view_df):,}** of **{len(plan_result.plan_df):,}** items  ·  "
            "Mode: **" + mode + "**  ·  "
            "All editable quantities must be non-negative whole numbers."
        )

        editor_key = (
            f"pp_editor::{weekday}::{target_date.isoformat()}::{mode}"
        )
        edited_df = st.data_editor(
            view_df[display_cols],
            column_config=column_config,
            disabled=disabled_cols,
            hide_index=True,
            width="stretch",
            key=editor_key,
        )

        # Persist edits back to session state cleanly
        stock_changed = False
        approved_changed = False
        for _, ed_row in edited_df.iterrows():
            code = str(ed_row["Item Code"])
            orig_row_matches = view_df[view_df["Item Code"] == code]
            if orig_row_matches.empty:
                continue
            orig_row = orig_row_matches.iloc[0]

            new_confirmed = bool(ed_row["Stock Entered"])
            raw_new_stock = ed_row["Existing Usable Prepared Stock"]
            new_stock = 0 if pd.isna(raw_new_stock) else max(0, int(raw_new_stock))
            orig_stock = int(orig_row["Existing Usable Prepared Stock"])
            orig_confirmed = bool(orig_row["Stock Entered"])

            # Typing a stock value (>0) automatically confirms stock entry
            if new_stock > 0 or new_confirmed:
                if stock_entries.get(code) != new_stock:
                    stock_entries[code] = new_stock
                    stock_changed = True
            elif orig_confirmed and not new_confirmed:
                stock_entries[code] = None
                stock_changed = True

            raw_new_approved = ed_row["Final Approved Production Qty"]
            new_approved = (
                0 if pd.isna(raw_new_approved) else max(0, int(raw_new_approved))
            )
            orig_rec = int(orig_row["Recommended Production Qty"])
            orig_approved = int(orig_row["Final Approved Production Qty"])

            if new_approved != orig_approved:
                if new_approved == orig_rec:
                    approved_overrides.pop(code, None)
                else:
                    approved_overrides[code] = new_approved
                approved_changed = True

        if stock_changed or approved_changed:
            st.session_state[stock_state_key] = stock_entries
            st.session_state[approved_state_key] = approved_overrides
            st.rerun()

    return plan_result


def _render_kitchen_summary(plan_result: ProductionPlanResult) -> None:
    """Render the clean kitchen preparation summary and Excel export button."""
    render_section_header(
        "Kitchen Preparation Summary",
        "Final approved quantities ready to share with the kitchen team.",
    )

    with st.container(border=True):
        top_left, top_right = st.columns([2.2, 1.0])
        with top_left:
            st.markdown(
                f"**{plan_result.weekday} · "
                f"{plan_result.target_date.isoformat() if plan_result.target_date else ''}**  "
                f"({plan_result.mode}) — "
                f"**{plan_result.total_final_approved:,}** total portions approved"
            )
            if plan_result.overridden_item_count > 0:
                st.caption(
                    f"{plan_result.overridden_item_count:,} item(s) manually overridden "
                    "by the manager."
                )
        with top_right:
            excel_bytes = export_production_plan_to_excel(plan_result)
            export_date = (
                plan_result.target_date.isoformat()
                if plan_result.target_date
                else "plan"
            )
            st.download_button(
                label="Export Production Plan (.xlsx)",
                data=excel_bytes,
                file_name=f"Old_Mirchi_Production_Plan_{export_date}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
            )

        summary_col_config = {
            "Item Code": st.column_config.TextColumn("Item Code", width="small"),
            "Item Name": st.column_config.TextColumn("Item Name", width="large"),
            "Predicted Demand": st.column_config.NumberColumn(
                "Predicted Demand", format="%,d", width="small"
            ),
            "Prepared Stock": st.column_config.NumberColumn(
                "Prepared Stock", format="%,d", width="small"
            ),
            "Stock Confirmation Status": st.column_config.TextColumn(
                "Stock Confirmation Status", width="medium"
            ),
            "Final Production Quantity": st.column_config.NumberColumn(
                "Final Production Quantity", format="%,d", width="medium"
            ),
        }

        st.dataframe(
            plan_result.summary_df,
            column_config=summary_col_config,
            hide_index=True,
            width="stretch",
            height=400,
        )


def render_production_planning_page(validated_df: pd.DataFrame) -> None:
    """Render the Phase 3 Stock-Aware Production Planning page."""
    last_wd_key = "_pp_last_weekday"
    target_date_key = "pp_target_date"
    default_wd = st.session_state.get("pred_weekday", list(PREDICTION_WEEKDAYS)[0])
    current_wd = st.session_state.get("pp_weekday", default_wd)

    if (
        st.session_state.get(last_wd_key) != current_wd
        or target_date_key not in st.session_state
    ):
        # Reuse Phase 2 target date if already chosen for the same weekday
        if (
            "pred_target_date" in st.session_state
            and st.session_state.get("pred_weekday") == current_wd
        ):
            st.session_state[target_date_key] = st.session_state["pred_target_date"]
        else:
            st.session_state[target_date_key] = suggest_next_target_date(
                validated_df, current_wd
            )
        st.session_state[last_wd_key] = current_wd

    preview_date = st.session_state[target_date_key]
    current_mode = st.session_state.get("pp_mode", MODE_STOCK_ADJUSTED)

    render_page_header(
        title="Production Planning",
        subtitle="Stock-aware kitchen preparation planning driven by live sales predictions.",
        badges=[
            (f"📅 {current_wd}, {preview_date.isoformat()}", "teal"),
            (current_mode, "neutral"),
        ],
    )

    # Session-persistence notice
    render_meta_bar(
        left_html=(
            "<strong>Session-Based Storage:</strong> Stock entries and approvals are "
            "stored in this browser session only and are <strong>not permanently saved</strong>."
        ),
        right_html="Original sales workbook is never modified",
    )

    # Controls card
    with st.container(border=True):
        c1, c2, c3 = st.columns([1.2, 1.2, 1.4])
        with c1:
            selected_weekday = st.selectbox(
                "Target Weekday",
                options=list(PREDICTION_WEEKDAYS),
                index=list(PREDICTION_WEEKDAYS).index(current_wd)
                if current_wd in PREDICTION_WEEKDAYS
                else 0,
                key="pp_weekday",
            )
        if st.session_state.get(last_wd_key) != selected_weekday:
            st.session_state[target_date_key] = suggest_next_target_date(
                validated_df, selected_weekday
            )
            st.session_state[last_wd_key] = selected_weekday

        with c2:
            target_date = st.date_input(
                "Target Production Date",
                key=target_date_key,
                help="Uses the Sales Prediction Engine strictly before this date.",
            )
        with c3:
            selected_mode = st.radio(
                "Production Mode",
                options=list(PRODUCTION_MODES),
                index=1 if current_mode == MODE_STOCK_ADJUSTED else 0,
                horizontal=True,
                key="pp_mode",
            )

    # Reuse the existing Phase 2 prediction engine directly (no duplicate calculation)
    try:
        prediction_result = generate_sales_prediction(
            df=validated_df,
            weekday=selected_weekday,
            target_date=target_date,
            lookback_count=LOOKBACK_REPORT_COUNT,
        )
    except ValueError as exc:
        st.error(str(exc))
        return

    for warning_msg in prediction_result.warnings:
        st.warning(warning_msg)

    stock_state_key = f"pp_stock::{selected_weekday}::{target_date.isoformat()}"
    approved_state_key = (
        f"pp_approved::{selected_weekday}::{target_date.isoformat()}::{selected_mode}"
    )

    # Compute current KPIs from session state before rendering KPI cards
    current_plan = build_production_plan(
        predictions_df=prediction_result.predictions_df,
        mode=selected_mode,
        stock_entries=st.session_state.get(stock_state_key, {}),
        approved_overrides=st.session_state.get(approved_state_key, {}),
        target_date=target_date,
        weekday=selected_weekday,
    )

    # Stock confirmation visibility strip + safeguard warning
    conf_pct = current_plan.stock_confirmation_pct
    render_meta_bar(
        left_html=(
            f"<strong>Stock Confirmation Progress:</strong> "
            f"<code>{current_plan.confirmed_stock_items:,}</code> confirmed &nbsp;·&nbsp; "
            f"<code>{current_plan.unconfirmed_stock_items:,}</code> unconfirmed &nbsp;·&nbsp; "
            f"<code>{current_plan.total_items:,}</code> total items"
        ),
        right_html=f"Confirmed: <strong>{conf_pct:.1f}%</strong>",
    )

    if (
        selected_mode == MODE_STOCK_ADJUSTED
        and not current_plan.is_stock_fully_confirmed
    ):
        st.warning(
            f"**Incomplete Stock Data ({current_plan.unconfirmed_stock_items:,} of "
            f"{current_plan.total_items:,} item(s) unconfirmed):** "
            "Unentered stock is **not** assumed to be confirmed zero stock. "
            "Recommendations for unconfirmed items are **provisional** — "
            "this stock-adjusted plan is **not yet fully verified**."
        )
    elif (
        selected_mode == MODE_STOCK_ADJUSTED
        and current_plan.is_stock_fully_confirmed
    ):
        st.success(
            f"All **{current_plan.total_items:,}** menu items have confirmed stock entries "
            "(100.0%). Stock-adjusted recommendations are verified."
        )

    render_kpi_cards(
        [
            {
                "label": "Total Predicted Demand",
                "value": f"{current_plan.total_predicted_demand:,}",
                "sub": f"{current_plan.total_items:,} menu items",
                "icon": "📊",
                "tone": "navy",
            },
            {
                "label": "Confirmed Existing Stock",
                "value": f"{current_plan.total_confirmed_existing_stock:,}",
                "sub": f"{current_plan.confirmed_stock_items:,} items confirmed ({conf_pct:.1f}%)",
                "sub_tone": "pos" if current_plan.is_stock_fully_confirmed else "",
                "icon": "🧺",
                "tone": "teal",
            },
            {
                "label": "Unconfirmed Stock Items",
                "value": f"{current_plan.unconfirmed_stock_items:,}",
                "sub": (
                    "Not assumed zero"
                    if current_plan.unconfirmed_stock_items > 0
                    else "100% confirmed"
                ),
                "sub_tone": "warn" if current_plan.unconfirmed_stock_items > 0 else "pos",
                "icon": "⚠️",
                "tone": "amber",
            },
            {
                "label": "Additional Prod. Required",
                "value": f"{current_plan.total_additional_required:,}",
                "sub": (
                    "Forecast Only (no deduction)"
                    if selected_mode == MODE_FORECAST_ONLY
                    else (
                        "Verified (100% confirmed)"
                        if current_plan.is_stock_fully_confirmed
                        else "Provisional — stock incomplete"
                    )
                ),
                "sub_tone": (
                    "warn"
                    if (
                        selected_mode == MODE_STOCK_ADJUSTED
                        and not current_plan.is_stock_fully_confirmed
                    )
                    else ""
                ),
                "icon": "⚙️",
                "tone": "slate",
            },
            {
                "label": "Final Approved Production",
                "value": f"{current_plan.total_final_approved:,}",
                "sub": (
                    f"{current_plan.overridden_item_count:,} manual override(s)"
                    if current_plan.overridden_item_count > 0
                    else "Matches recommended"
                ),
                "sub_tone": "warn" if current_plan.overridden_item_count > 0 else "pos",
                "icon": "✔",
                "tone": "emerald",
            },
        ]
    )

    # Render editable stock & approval table
    final_plan = _render_editable_stock_table(
        predictions_df=prediction_result.predictions_df,
        mode=selected_mode,
        weekday=selected_weekday,
        target_date=target_date,
        stock_state_key=stock_state_key,
        approved_state_key=approved_state_key,
    )

    # Render kitchen preparation summary & Excel export
    _render_kitchen_summary(final_plan)
