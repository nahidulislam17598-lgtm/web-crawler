"""Salon Lead Cleaner CLI entry point."""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from cleaner.chains import tag_chains
from cleaner.clean import clean_businesses
from cleaner.collapse import collapse_businesses
from cleaner.icp import check_icp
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


def _write_run_log(
    output_dir: Path,
    stats: dict[str, int],
    multi_df,
    suite_df,
    name_col: str,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / "run_log.txt"
    lines = [
        f"Run timestamp: {datetime.now().isoformat(timespec='seconds')}",
        f"Raw rows: {stats['rows_in']}",
        f"Businesses: {stats['businesses_in']}",
        "",
        f"Multi-location businesses ({len(multi_df)}):",
    ]
    for _, row in multi_df.iterrows():
        lines.append(
            f"  - {row[name_col]} | {row['location_evidence']} | exclude_reason={row['exclude_reason'] or 'none'}"
        )
    lines.append("")
    lines.append(f"Salon-suite buildings ({len(suite_df)}):")
    for _, row in suite_df.iterrows():
        lines.append(f"  - {row[name_col]} | {row['location_evidence']}")

    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return log_path


def main() -> int:
    args = parse_args()
    try:
        config, file_frames, _missing_optional = validate_inputs(
            Path(args.input), Path(args.config)
        )
        merged_df = load_and_merge(file_frames, config)
        businesses_df, _contacts_df, stats = collapse_businesses(merged_df, config)
        cleaned_df = clean_businesses(businesses_df, config)
        icp_df = check_icp(cleaned_df, config)
        tagged_df = tag_chains(icp_df, config)
    except ValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    name_col = config["columns"]["required"]["name"]
    suite_df = tagged_df[tagged_df["location_type"] == "suite"]
    multi_df = tagged_df[tagged_df["location_type"] == "multi"]
    remaining_single_df = tagged_df[
        (tagged_df["exclude_reason"] == "") & (tagged_df["location_type"] == "single")
    ]

    run_stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    log_path = _write_run_log(
        Path("data/output") / run_stamp, stats, multi_df, suite_df, name_col
    )

    print(f"Suites ({len(suite_df)}):")
    for _, row in suite_df.iterrows():
        print(f"  - {row[name_col]}")

    print(f"Multi ({len(multi_df)}):")
    for _, row in multi_df.iterrows():
        print(f"  - {row[name_col]}: {row['location_evidence']}")

    print(f"Single-location remaining: {len(remaining_single_df)}")
    print(f"Run log written to: {log_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
