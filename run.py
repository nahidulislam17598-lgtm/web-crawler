"""Salon Lead Cleaner CLI entry point."""

import argparse
import sys
from pathlib import Path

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
    except ValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    name_col = config["columns"]["required"]["name"]

    print(f"Raw rows: {stats['rows_in']}")
    print(f"Businesses: {stats['businesses_in']}")

    print("website_kind counts:")
    for kind, count in icp_df["website_kind"].value_counts().items():
        print(f"  - {kind}: {count}")

    excluded_df = icp_df[icp_df["exclude_reason"] != ""]
    print("Exclusions by reason:")
    if excluded_df.empty:
        print("  - none: 0")
    else:
        for reason, group in excluded_df.groupby("exclude_reason", sort=True):
            names = ", ".join(group[name_col].astype(str).tolist())
            print(f"  - {reason}: {len(group)} ({names})")

    size_counts = icp_df["size_source"].value_counts().to_dict()
    print(
        "Size source counts: "
        f"trusted={size_counts.get('company_insights', 0)}, "
        f"untrusted={size_counts.get('untrusted_company_insights', 0)}, "
        f"no-size={size_counts.get('none', 0)}"
    )

    remaining_df = icp_df[icp_df["exclude_reason"] == ""]
    possible_solo_count = int(remaining_df["possible_solo"].sum()) if not remaining_df.empty else 0
    print(f"Remaining businesses: {len(remaining_df)}")
    print(f"possible_solo (remaining): {possible_solo_count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
