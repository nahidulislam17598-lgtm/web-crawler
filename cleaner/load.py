"""Load and merge Outscraper exports (Step 1)."""

import math
import re
from pathlib import Path

import pandas as pd


_FLOAT_INT_RE = re.compile(r"^(\d+)\.0+$")


def clean_float_int_str(value: object, blank_values: set[str]) -> str:
    """Convert float-looking integer values (e.g. 16783780364.0) to integer strings."""
    if value is None:
        return ""
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        if value.is_integer():
            return str(int(value))
        return str(value).strip()
    if isinstance(value, int):
        return str(value)

    text = str(value).strip()
    if text in blank_values:
        return ""
    match = _FLOAT_INT_RE.match(text)
    if match:
        return match.group(1)
    return text


def normalize_blank(value: object, blank_values: set[str]) -> object:
    """Normalize NaN, None, and configured blank strings to empty string."""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    if isinstance(value, str):
        stripped = value.strip()
        if stripped in blank_values:
            return ""
        return stripped
    return value


def _get_float_clean_columns(df: pd.DataFrame, config: dict) -> list[str]:
    cols_cfg = config.get("columns", {})
    req = cols_cfg.get("required", {})
    opt = cols_cfg.get("optional", {})
    candidates = [
        req.get("phone"),
        opt.get("contact_phone"),
        opt.get("postal_code"),
        "company_phone",
    ]
    return [c for c in candidates if c and c in df.columns]


def load_and_merge(
    file_frames: list[tuple[Path, pd.DataFrame]], config: dict
) -> pd.DataFrame:
    """Add source_file, union-merge all DataFrames, normalize blanks and float phone/zip values."""
    if not file_frames:
        return pd.DataFrame()

    frames_with_source: list[pd.DataFrame] = []
    for file_path, df in file_frames:
        copy = df.copy()
        copy["source_file"] = file_path.name
        frames_with_source.append(copy)

    merged = pd.concat(frames_with_source, ignore_index=True, sort=False)

    blank_values = {str(v) for v in config.get("blank_values", [])}
    blank_values.update({"", "nan", "NaN", "None", "null", "N/A", "Not Provided"})

    for col in merged.columns:
        merged[col] = merged[col].map(lambda v: normalize_blank(v, blank_values))

    for col in _get_float_clean_columns(merged, config):
        merged[col] = merged[col].map(lambda v: clean_float_int_str(v, blank_values))

    return merged
