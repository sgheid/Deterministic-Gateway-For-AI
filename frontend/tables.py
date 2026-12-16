"""Frontend tables: main information first, IDs and details in grey."""
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st

SECONDARY_STYLE = "color: #8a8f98"


@dataclass(frozen=True)
class Col:
    # Column to show: document field, header and display type.
    field: str
    label: str
    kind: str = "text"            # text, long, label, number, euro, date, datetime, list, check
    secondary: bool = False       # grey, placed last
    ref: dict | None = None       # turns a reference (e.g. an employee ID) into a readable name


def _value(value: Any, col: Col) -> Any:
    if col.ref is not None:
        value = [col.ref.get(v, v) for v in value] if isinstance(value, list) else col.ref.get(value, value)
    if isinstance(value, datetime):
        # Naive local time: dates across a clock change stay in the same column.
        return value.astimezone().replace(tzinfo=None)
    if col.kind == "label" and isinstance(value, str):
        return value.replace("_", " ").capitalize()
    if col.kind == "euro" and isinstance(value, int):
        return f"€{value:,}"
    if col.kind == "list":
        return value or []
    return value


def _config(col: Col):
    if col.kind == "date":
        return st.column_config.DatetimeColumn(col.label, format="DD/MM/YYYY")
    if col.kind == "datetime":
        return st.column_config.DatetimeColumn(col.label, format="DD/MM/YYYY HH:mm")
    if col.kind == "euro":
        return st.column_config.TextColumn(col.label, alignment="right")
    if col.kind == "number":
        return st.column_config.NumberColumn(col.label, format="%d", width="small")
    if col.kind == "list":
        return st.column_config.ListColumn(col.label)
    if col.kind == "check":
        return st.column_config.CheckboxColumn(col.label, width="small")
    if col.kind == "long":
        return st.column_config.TextColumn(col.label, width="large")
    return st.column_config.TextColumn(col.label)


def show_table(rows: list[dict[str, Any]], cols: list[Col]) -> None:
    # Only the given columns, in order; secondary ones in grey.
    labels = [c.label for c in cols]
    df = pd.DataFrame([[_value(row.get(c.field), c) for c in cols] for row in rows], columns=labels)
    secondary = [c.label for c in cols if c.secondary]
    data = df.style.map(lambda _: SECONDARY_STYLE, subset=secondary) if secondary else df
    st.dataframe(data, hide_index=True, width="stretch", column_config={c.label: _config(c) for c in cols})
