"""Responsive card renderer for user-facing tabular data."""

from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal

import pandas as pd
import streamlit as st


def _display_value(value):
    if value is None:
        return "—"
    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass
    if isinstance(value, (datetime, date)):
        return value.strftime("%d %b %Y")
    if isinstance(value, (float, Decimal)):
        return f"{float(value):,.2f}"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def render_table_cards(data, *, key: str, summary_fields: int = 3):
    """Render each DataFrame row as a compact summary card with full details."""
    if data is None:
        st.info("No records to display.")
        return
    frame = data.copy() if isinstance(data, pd.DataFrame) else pd.DataFrame(data)
    if frame.empty:
        st.info("No records to display.")
        return

    columns = list(frame.columns)
    for index, (_, row) in enumerate(frame.iterrows(), start=1):
        values = [(str(column), _display_value(row[column])) for column in columns]
        with st.container(border=True):
            heading = values[0][1] if values else f"Record {index}"
            st.markdown(f"**{heading or f'Record {index}'}**")
            visible = values[1:summary_fields + 1]
            if visible:
                metric_cols = st.columns(min(3, len(visible)))
                for col, (label, value) in zip(metric_cols, visible):
                    with col:
                        st.caption(label)
                        st.markdown(f"**{value}**")
            with st.expander("View Details", expanded=False):
                for start in range(0, len(values), 2):
                    pair = values[start:start + 2]
                    detail_cols = st.columns(len(pair))
                    for col, (label, value) in zip(detail_cols, pair):
                        with col:
                            st.caption(label)
                            st.write(value)
