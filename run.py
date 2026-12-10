"""Salon Lead Cleaner CLI entry point."""

import argparse
import sys
from pathlib import Path

import pandas as pd
import yaml


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Salon Lead Cleaner")
    parser.add_argument("--input", required=True, help="Input .xlsx/.csv file or folder")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of rows/businesses")
    parser.add_argument("--no-crawl", action="store_true", help="Skip website crawling")
    parser.add_argument("--refresh", action="store_true", help="Ignore crawl cache")
    parser.add_argument("--tam-base", type=int, default=None, help="TAM base count")
    return parser.parse_args()


def load_config(config_path: Path) -> dict:
    if not config_path.is_file():
        print(f"Error: Config file not found: {config_path}", file=sys.stderr)
        sys.exit(1)
    try:
        with config_path.open("r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except Exception as exc:
        print(f"Error: Failed to load config {config_path}: {exc}", file=sys.stderr)
        sys.exit(1)
    if not isinstance(config, dict):
        print(f"Error: Invalid config format in {config_path}", file=sys.stderr)
        sys.exit(1)
    return config


def discover_input_files(input_path: Path) -> list[Path]:
    if not input_path.exists():
        print(f"Error: Input path does not exist: {input_path}", file=sys.stderr)
        sys.exit(1)
    if input_path.is_file():
        if input_path.suffix.lower() not in {".xlsx", ".csv"}:
            print(f"Error: Unsupported file type: {input_path.name}", file=sys.stderr)
            sys.exit(1)
        return [input_path]
    if input_path.is_dir():
        files = sorted(
            p
            for p in input_path.iterdir()
            if p.is_file() and p.suffix.lower() in {".xlsx", ".csv"}
        )
        if not files:
            print(f"Error: No .xlsx or .csv files found in {input_path}", file=sys.stderr)
            sys.exit(1)
        return files
    print(f"Error: Invalid input path: {input_path}", file=sys.stderr)
    sys.exit(1)


def read_input_file(file_path: Path) -> pd.DataFrame:
    suffix = file_path.suffix.lower()
    if suffix == ".xlsx":
        return pd.read_excel(file_path, sheet_name=0, engine="openpyxl")
    if suffix == ".csv":
        for encoding in ("utf-8-sig", "latin-1"):
            try:
                return pd.read_csv(file_path, encoding=encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError(f"Could not decode CSV file with utf-8-sig or latin-1: {file_path.name}")
    raise ValueError(f"Unsupported file extension: {file_path.name}")


def main() -> int:
    args = parse_args()
    load_config(Path(args.config))
    files = discover_input_files(Path(args.input))

    total_rows = 0
    print(f"Files found: {len(files)}")
    for file_path in files:
        try:
            df = read_input_file(file_path)
        except Exception as exc:
            print(f"Error reading {file_path.name}: {exc}", file=sys.stderr)
            return 1
        row_count = len(df)
        total_rows += row_count
        print(f"  - {file_path.name}: {row_count} rows")

    print(f"Total: {len(files)} files, {total_rows} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
