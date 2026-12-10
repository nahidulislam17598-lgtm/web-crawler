"""Input and configuration validation (Step 0)."""

from pathlib import Path

import pandas as pd
import yaml


REQUIRED_CONFIG_KEYS = (
    "columns",
    "blank_values",
    "operational_status",
    "social_domains",
    "booking_platform_domains",
    "name_stopwords",
    "exclude_domains",
    "exclude_subtypes",
    "icp_keywords",
    "icp",
    "platform_names",
    "priority",
    "chain_brands",
    "suite_brands",
    "builtwith_categories",
    "builtwith_payment_column",
    "square_payments_counts_as_A",
    "signatures",
    "crawl",
    "free_email_domains",
    "generic_email_prefixes",
    "title_rank",
    "spot_check",
    "sample_coverage",
)


class ValidationError(Exception):
    """Raised when input files or configuration fail validation."""


def load_config(config_path: Path) -> dict:
    """Load and validate config.yaml."""
    if not config_path.is_file():
        raise ValidationError(f"Config file not found: {config_path}")
    try:
        with config_path.open("r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except Exception as exc:
        raise ValidationError(f"Failed to parse config {config_path}: {exc}") from exc

    if not isinstance(config, dict):
        raise ValidationError(f"Invalid config format in {config_path}: expected a mapping")

    missing_keys = [key for key in REQUIRED_CONFIG_KEYS if key not in config]
    if missing_keys:
        raise ValidationError(f"Missing required config key(s): {', '.join(missing_keys)}")

    columns_cfg = config.get("columns", {})
    if not isinstance(columns_cfg, dict) or "required" not in columns_cfg or "optional" not in columns_cfg:
        raise ValidationError("Config 'columns' must define 'required' and 'optional' mappings")

    return config


def discover_input_files(input_path: Path) -> list[Path]:
    """Find all .xlsx and .csv files from a file or folder path."""
    if not input_path.exists():
        raise ValidationError(f"Input path does not exist: {input_path}")

    if input_path.is_file():
        if input_path.suffix.lower() not in {".xlsx", ".csv"}:
            raise ValidationError(f"Unsupported file type: {input_path.name}")
        return [input_path]

    if input_path.is_dir():
        files = sorted(
            p
            for p in input_path.iterdir()
            if p.is_file()
            and not p.name.startswith("~$")
            and p.suffix.lower() in {".xlsx", ".csv"}
        )
        if not files:
            raise ValidationError(f"No .xlsx or .csv files found in {input_path}")
        return files

    raise ValidationError(f"Invalid input path: {input_path}")


def read_raw_file(file_path: Path) -> pd.DataFrame:
    """Read the first sheet of an .xlsx file or a .csv file (utf-8-sig, then latin-1)."""
    suffix = file_path.suffix.lower()
    if suffix == ".xlsx":
        try:
            return pd.read_excel(file_path, sheet_name=0, engine="openpyxl")
        except Exception as exc:
            raise ValidationError(f"Could not open Excel file {file_path.name}: {exc}") from exc

    if suffix == ".csv":
        for encoding in ("utf-8-sig", "latin-1"):
            try:
                return pd.read_csv(file_path, encoding=encoding)
            except UnicodeDecodeError:
                continue
            except Exception as exc:
                raise ValidationError(f"Could not open CSV file {file_path.name}: {exc}") from exc
        raise ValidationError(f"Could not decode CSV file {file_path.name} with utf-8-sig or latin-1")

    raise ValidationError(f"Unsupported file extension: {file_path.name}")


def validate_file_columns(df: pd.DataFrame, file_name: str, config: dict) -> list[str]:
    """Ensure all required columns exist; return missing optional column names."""
    existing = set(df.columns)
    required_cols = list(config["columns"]["required"].values())
    missing_required = [col for col in required_cols if col not in existing]
    if missing_required:
        raise ValidationError(
            f"Missing required column(s) in {file_name}: {', '.join(missing_required)}"
        )

    optional_cols = list(config["columns"]["optional"].values())
    return [col for col in optional_cols if col not in existing]


def _extract_queries(df: pd.DataFrame, query_col: str, blank_values: set[str]) -> list[str]:
    if query_col not in df.columns:
        return []
    queries = []
    seen = set()
    for val in df[query_col]:
        if pd.isna(val):
            continue
        text = str(val).strip()
        if text in blank_values:
            continue
        if text not in seen:
            seen.add(text)
            queries.append(text)
    return queries


def validate_inputs(
    input_path: Path, config_path: Path
) -> tuple[dict, list[tuple[Path, pd.DataFrame]], list[str]]:
    """Run all Step 0 validation checks and print summary info."""
    config = load_config(config_path)
    files = discover_input_files(input_path)

    query_col = config["columns"]["required"]["query"]
    blank_values = {str(v) for v in config.get("blank_values", [])}

    file_frames: list[tuple[Path, pd.DataFrame]] = []
    all_missing_optional: set[str] = set()
    total_rows = 0

    print(f"Files found: {len(files)}")
    for file_path in files:
        df = read_raw_file(file_path)
        missing_opt = validate_file_columns(df, file_path.name, config)
        all_missing_optional.update(missing_opt)

        queries = _extract_queries(df, query_col, blank_values)
        row_count = len(df)
        total_rows += row_count
        queries_str = ", ".join(queries) if queries else "(none)"
        print(f"  - {file_path.name}: {row_count} rows | queries ({len(queries)}): {queries_str}")
        if missing_opt:
            print(f"    missing optional columns: {', '.join(missing_opt)}")

        file_frames.append((file_path, df))

    sorted_missing = sorted(all_missing_optional)
    if sorted_missing:
        print(f"Optional columns missing: {', '.join(sorted_missing)}")
    else:
        print("Optional columns missing: none")
    print(f"Total: {len(files)} files, {total_rows} rows")
    return config, file_frames, sorted_missing
