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
from cleaner.software import detect_software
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
        soft_df = detect_software(tagged_df, config)
    except ValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    name_col = config["columns"]["required"]["name"]

    # Step 5 printout: newly excluded in Step 5 only (full list goes to run_log.txt)
    newly_suite_df = soft_df[soft_df["exclude_reason"] == "salon_suite_building"]
    newly_multi_df = soft_df[soft_df["exclude_reason"] == "multi_location"]
    all_suite_df = soft_df[soft_df["location_type"] == "suite"]
    all_multi_df = soft_df[soft_df["location_type"] == "multi"]

    run_stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    log_path = _write_run_log(
        Path("data/output") / run_stamp, stats, all_multi_df, all_suite_df, name_col
    )

    print(f"Step 5 newly excluded suites ({len(newly_suite_df)}):")
    for _, row in newly_suite_df.iterrows():
        print(f"  - {row[name_col]}")

    print(f"Step 5 newly excluded multi ({len(newly_multi_df)}):")
    for _, row in newly_multi_df.iterrows():
        print(f"  - {row[name_col]}: {row['location_evidence']}")

    # Step 6 printout for the single-location businesses that entered Step 6
    single_pool = soft_df[
        (soft_df["location_type"] == "single")
        & (soft_df["exclude_reason"].isin(["", "competitor_user"]))
    ]
    print(f"\nSingle-location businesses in Step 6: {len(single_pool)}")

    print("Count per group:")
    for grp, cnt in single_pool["group"].value_counts().items():
        print(f"  - {grp}: {cnt}")

    print("Count per software_source:")
    for src, cnt in single_pool["software_source"].value_counts().items():
        print(f"  - {src}: {cnt}")

    group_a = single_pool[single_pool["group"] == "A"]
    print(f"Group A split by tool ({len(group_a)}):")
    for tool, cnt in group_a["software"].value_counts().items():
        print(f"  - {tool}: {cnt}")

    competitors = single_pool[single_pool["group"] == "competitor"]
    print(f"Competitors ({len(competitors)}):")
    for _, row in competitors.iterrows():
        print(f"  - {row[name_col]} ({row['software']})")

    need_crawl = single_pool[single_pool["needs_crawl"]]
    print(f"Still need crawling: {len(need_crawl)}")

    unknown_df = single_pool[single_pool["group"] == "unknown"]
    print(f"Unknown ({len(unknown_df)}) by website_kind:")
    for kind, cnt in unknown_df["website_kind"].value_counts().items():
        print(f"  - {kind}: {cnt}")

    print(f"Run log written to: {log_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
