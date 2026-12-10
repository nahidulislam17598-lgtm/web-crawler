"""Collapse raw rows into one row per business plus a contacts table (Step 2)."""

import pandas as pd


CONTACT_FIELDS = (
    "email",
    "email_status",
    "full_name",
    "title",
    "contact_phone",
    "contact_linkedin",
)


def _join_distinct_queries(series: pd.Series) -> str:
    seen: set[str] = set()
    ordered: list[str] = []
    for val in series:
        text = str(val).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        ordered.append(text)
    return " | ".join(ordered)


def _build_contacts_table(merged_df: pd.DataFrame, config: dict) -> pd.DataFrame:
    cols_cfg = config["columns"]
    req = cols_cfg["required"]
    opt = cols_cfg["optional"]

    place_id_col = req["place_id"]
    data: dict[str, pd.Series] = {"place_id": merged_df[place_id_col]}

    for field in CONTACT_FIELDS:
        source_col = opt.get(field)
        if source_col and source_col in merged_df.columns:
            data[field] = merged_df[source_col].astype(str)
        else:
            data[field] = pd.Series([""] * len(merged_df), index=merged_df.index)

    contacts_df = pd.DataFrame(data)
    non_blank_mask = contacts_df[list(CONTACT_FIELDS)].apply(
        lambda row: any(str(v).strip() != "" for v in row), axis=1
    )
    return contacts_df[non_blank_mask].reset_index(drop=True)


def collapse_businesses(
    merged_df: pd.DataFrame, config: dict
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Group merged rows by place_id into (businesses_df, contacts_df, stats)."""
    if merged_df.empty:
        empty_contacts = pd.DataFrame(columns=["place_id", *CONTACT_FIELDS])
        return merged_df.copy(), empty_contacts, {"rows_in": 0, "businesses_in": 0}

    req = config["columns"]["required"]
    place_id_col = req["place_id"]
    query_col = req["query"]

    rows_in = len(merged_df)
    grouped = merged_df.groupby(place_id_col, sort=False, as_index=False)

    businesses_df = grouped.first()
    queries_series = (
        merged_df.groupby(place_id_col, sort=False)[query_col]
        .apply(_join_distinct_queries)
        .reset_index(drop=True)
    )
    row_counts = (
        merged_df.groupby(place_id_col, sort=False)[place_id_col]
        .size()
        .reset_index(drop=True)
    )

    businesses_df["queries"] = queries_series
    businesses_df["contact_rows"] = row_counts

    contacts_df = _build_contacts_table(merged_df, config)
    stats = {
        "rows_in": rows_in,
        "businesses_in": len(businesses_df),
    }
    return businesses_df, contacts_df, stats
