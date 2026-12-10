"""Salon Lead Cleaner CLI entry point."""

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from cleaner.chains import tag_chains
from cleaner.clean import clean_businesses
from cleaner.collapse import collapse_businesses
from cleaner.crawl import crawl_websites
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
    start_time = time.perf_counter()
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
        crawled_df, crawl_stats = crawl_websites(
            soft_df,
            config,
            cache_dir=Path("cache"),
            refresh=args.refresh,
            no_crawl=args.no_crawl,
        )
    except ValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    name_col = config["columns"]["required"]["name"]
    all_suite_df = crawled_df[crawled_df["location_type"] == "suite"]
    all_multi_df = crawled_df[crawled_df["location_type"] == "multi"]

    run_stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    log_path = _write_run_log(
        Path("data/output") / run_stamp, stats, all_multi_df, all_suite_df, name_col
    )

    print(
        f"\nCrawl summary: sites={crawl_stats['sites_attempted']}, "
        f"pages_fetched={crawl_stats['pages_fetched']}, "
        f"cache_hits={crawl_stats['cache_hits']}"
    )
    print("fetch_status counts:")
    for fs, cnt in sorted(crawl_stats["fetch_status_counts"].items()):
        print(f"  - {fs}: {cnt}")

    crawled_rows = crawled_df[crawled_df["fetch_status"] != ""]
    print(f"\nCrawled businesses split ({len(crawled_rows)}):")
    group_a = crawled_rows[crawled_rows["group"] == "A"]
    other_b = crawled_rows[(crawled_rows["group"] == "B") & (crawled_rows["software"] != "none_found")]
    none_b = crawled_rows[(crawled_rows["group"] == "B") & (crawled_rows["software"] == "none_found")]
    comp = crawled_rows[crawled_rows["group"] == "competitor"]
    failed_unk = crawled_rows[crawled_rows["group"] == "unknown"]

    print(f"  - Group A ({len(group_a)}):")
    for tool, cnt in group_a["software"].value_counts().items():
        print(f"      * {tool}: {cnt}")
    print(f"  - Other -> B: {len(other_b)}")
    print(f"  - Competitor: {len(comp)}")
    print(f"  - No tool found -> B: {len(none_b)}")
    print(f"  - Failed -> unknown: {len(failed_unk)}")

    print("\nCrawled businesses table (name | group | software | fetch_status | evidence):")
    for _, row in crawled_rows.iterrows():
        print(
            f"  | {row[name_col]} | {row['group']} | {row['software']} | "
            f"{row['fetch_status']} | {row['software_evidence']}"
        )

    elapsed = time.perf_counter() - start_time
    print(f"\nRun log written to: {log_path}")
    print(f"Elapsed: {elapsed:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
