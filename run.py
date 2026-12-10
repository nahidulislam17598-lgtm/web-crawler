"""Salon Lead Cleaner CLI entry point."""

import argparse
import sys
from pathlib import Path

from cleaner.load import load_and_merge
from cleaner.validate import ValidationError, validate_inputs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Salon Lead Cleaner")
    parser.add_argument("--input", required=True, help="Input .xlsx/.csv file or folder")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of rows/businesses")
    parser.add_argument("--no-crawl", action="store_true", help="Skip website crawling")
    parser.add_argument("--refresh", action="store_true", help="Ignore crawl cache")
    parser.add_argument("--tam-base", type=int, default=None, help="TAM base count")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config, file_frames, _missing_optional = validate_inputs(
            Path(args.input), Path(args.config)
        )
        merged_df = load_and_merge(file_frames, config)
    except ValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Merged rows: {len(merged_df)}, columns: {len(merged_df.columns)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
