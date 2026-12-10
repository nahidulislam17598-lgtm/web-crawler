"""Tests for cleaner/load.py."""

from pathlib import Path

from cleaner.load import clean_float_int_str, load_and_merge
from cleaner.validate import validate_inputs

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config.yaml"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_union_merge_and_source_file():
    config, file_frames, _ = validate_inputs(FIXTURES_DIR, CONFIG_PATH)
    merged = load_and_merge(file_frames, config)

    assert len(merged) == 18
    assert "source_file" in merged.columns
    assert set(merged["source_file"]) == {"sample_salons_a.xlsx", "sample_salons_b.xlsx"}

    # BuiltWith columns from both files are present in the union
    assert "website.builtwith.Widgets" in merged.columns
    assert "website.builtwith.Content Management System" in merged.columns
    assert "website.builtwith.Payment" in merged.columns
    assert "website.builtwith.JavaScript Libraries and Functions" in merged.columns
    assert "domain.builtwith.Widgets" in merged.columns


def test_float_phones_and_zips_converted():
    config, file_frames, _ = validate_inputs(FIXTURES_DIR, CONFIG_PATH)
    merged = load_and_merge(file_frames, config)

    # Row with float contact_phones (16783780364.0)
    aurora = merged[merged["place_id"] == "ChIJ_FAKE_001"].iloc[0]
    assert aurora["contact_phones"] == "16783780364"
    assert aurora["postal_code"] == "30324"

    # Row with float phone (16783780364.0)
    tranquil = merged[merged["place_id"] == "ChIJ_FAKE_015"].iloc[0]
    assert tranquil["phone"] == "16783780364"


def test_blank_values_normalized():
    config, file_frames, _ = validate_inputs(FIXTURES_DIR, CONFIG_PATH)
    merged = load_and_merge(file_frames, config)

    # ChIJ_FAKE_010 has website="N/A", domain="null"
    row_10 = merged[merged["place_id"] == "ChIJ_FAKE_010"].iloc[0]
    assert row_10["website"] == ""
    assert row_10["domain"] == ""

    # ChIJ_FAKE_001 third row has email="Not Provided"
    row_np = merged[merged["place_id"] == "ChIJ_FAKE_001"].iloc[2]
    assert row_np["email"] == ""
    assert row_np["full_name"] == ""


def test_clean_float_int_str_unit():
    blanks = {"", "N/A", "nan"}
    assert clean_float_int_str(16783780364.0, blanks) == "16783780364"
    assert clean_float_int_str("30324.0", blanks) == "30324"
    assert clean_float_int_str("+1 404-555-0101", blanks) == "+1 404-555-0101"
    assert clean_float_int_str(None, blanks) == ""
    assert clean_float_int_str("N/A", blanks) == ""
