"""Salon Lead Cleaner CLI entry point."""

import argparse
import sys
from pathlib import Path

from cleaner.collapse import collapse_businesses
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
        businesses_df, contacts_df, stats = collapse_businesses(merged_df, config)
    except ValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    place_id_col = config["columns"]["required"]["place_id"]
    multi_query_count = int(businesses_df["queries"].str.contains(" \\| ", regex=True).sum()) if not businesses_df.empty else 0
    max_rows_per_business = int(businesses_df["contact_rows"].max()) if not businesses_df.empty else 0
    places_with_contact = set(contacts_df["place_id"]) if not contacts_df.empty else set()
    no_contact_count = int((~businesses_df[place_id_col].isin(places_with_contact)).sum()) if not businesses_df.empty else 0

    print(f"Raw rows: {stats['rows_in']}")
    print(f"Businesses: {stats['businesses_in']}")
    print(f"Contact rows: {len(contacts_df)}")
    print(f"Businesses found in more than one query: {multi_query_count}")
    print(f"Max rows per business: {max_rows_per_business}")
    print(f"Businesses with no contact: {no_contact_count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
