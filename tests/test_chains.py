"""Tests for cleaner/chains.py (Step 5)."""

from pathlib import Path

import pandas as pd

from cleaner.chains import tag_chains
from cleaner.clean import clean_businesses
from cleaner.collapse import collapse_businesses
from cleaner.icp import check_icp
from cleaner.load import load_and_merge
from cleaner.validate import load_config, validate_inputs

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config.yaml"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _run_pipeline_to_chains(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    cleaned = clean_businesses(df, config)
    icp = check_icp(cleaned, config)
    return tag_chains(icp, config)


def test_chains_on_fixtures():
    config, file_frames, _ = validate_inputs(FIXTURES_DIR, CONFIG_PATH)
    merged = load_and_merge(file_frames, config)
    businesses, _, _ = collapse_businesses(merged, config)
    tagged = _run_pipeline_to_chains(businesses, config)

    # 3 branches on same own domain -> multi_location with domain_at_3_places
    for pid in ("ChIJ_FAKE_005", "ChIJ_FAKE_006", "ChIJ_FAKE_007"):
        row = tagged[tagged["place_id"] == pid].iloc[0]
        assert row["location_type"] == "multi"
        assert "domain_at_3_places" in row["location_evidence"]
        assert row["exclude_reason"] == "multi_location"

    # 3 salons with no website -> must stay single
    for pid in ("ChIJ_FAKE_009", "ChIJ_FAKE_010", "ChIJ_FAKE_011"):
        row = tagged[tagged["place_id"] == pid].iloc[0]
        assert row["location_type"] == "single"
        assert row["exclude_reason"] == ""

    # 2 salons on mysite.vagaro.com -> booking_page domain, must stay single
    for pid in ("ChIJ_FAKE_012", "ChIJ_FAKE_013"):
        row = tagged[tagged["place_id"] == pid].iloc[0]
        assert row["location_type"] == "single"
        assert row["exclude_reason"] == ""


def test_known_brand_and_suite_brand():
    config = load_config(CONFIG_PATH)
    df = pd.DataFrame(
        [
            {
                "place_id": "P_PBT",
                "name": "Palm Beach Tan",
                "query": "tanning salon",
                "type": "Tanning salon",
                "subtypes": "Tanning salon",
                "phone": "4045550101",
                "website": "https://palmbeachtan.example.com/atl",
                "domain": "palmbeachtan.example.com",
                "address": "1 Main St",
                "city": "Atlanta",
                "state_code": "GA",
                "business_status": "OPERATIONAL",
            },
            {
                "place_id": "P_SUITE",
                "name": "Sola Salon Studios",
                "query": "hair salon",
                "type": "Hair salon",
                "subtypes": "Hair salon",
                "phone": "4045550102",
                "website": "https://solasalonstudios.example.com",
                "domain": "solasalonstudios.example.com",
                "address": "2 Main St",
                "city": "Atlanta",
                "state_code": "GA",
                "business_status": "OPERATIONAL",
            },
        ]
    )
    tagged = _run_pipeline_to_chains(df, config)
    assert tagged.loc[0, "location_type"] == "multi"
    assert "known_brand:palm beach tan" in tagged.loc[0, "location_evidence"]
    assert tagged.loc[0, "exclude_reason"] == "multi_location"

    assert tagged.loc[1, "location_type"] == "suite"
    assert tagged.loc[1, "exclude_reason"] == "salon_suite_building"


def test_tan_cult_stays_single():
    config = load_config(CONFIG_PATH)
    df = pd.DataFrame(
        [
            {
                "place_id": "P_TANCULT",
                "name": "Tan Cult",
                "query": "tanning salon",
                "type": "Tanning salon",
                "subtypes": "Tanning salon",
                "phone": "4045550150",
                "website": "https://tancultatl.com",
                "domain": "tancultatl.com",
                "address": "10 Peachtree St",
                "city": "Atlanta",
                "state_code": "GA",
                "business_status": "OPERATIONAL",
            }
        ]
    )
    tagged = _run_pipeline_to_chains(df, config)
    assert tagged.loc[0, "location_type"] == "single"
    assert tagged.loc[0, "exclude_reason"] == ""


def test_zoca_subdomains_stay_single():
    config = load_config(CONFIG_PATH)
    df = pd.DataFrame(
        [
            {
                "place_id": "P_ZOCA_1",
                "name": "Alpha Hair",
                "query": "hair salon",
                "type": "Hair salon",
                "subtypes": "Hair salon",
                "phone": "4045550151",
                "website": "https://alphahair.zoca.com",
                "domain": "alphahair.zoca.com",
                "address": "11 Peachtree St",
                "city": "Atlanta",
                "state_code": "GA",
                "business_status": "OPERATIONAL",
            },
            {
                "place_id": "P_ZOCA_2",
                "name": "Beta Nails",
                "query": "nail salon",
                "type": "Nail salon",
                "subtypes": "Nail salon",
                "phone": "4045550152",
                "website": "https://betanails.zoca.com",
                "domain": "betanails.zoca.com",
                "address": "12 Peachtree St",
                "city": "Atlanta",
                "state_code": "GA",
                "business_status": "OPERATIONAL",
            },
        ]
    )
    tagged = _run_pipeline_to_chains(df, config)
    assert tagged.loc[0, "location_type"] == "single"
    assert tagged.loc[1, "location_type"] == "single"
    assert tagged.loc[0, "exclude_reason"] == ""
    assert tagged.loc[1, "exclude_reason"] == ""


def test_step4_exclude_reason_not_overwritten_by_chains():
    config = load_config(CONFIG_PATH)
    df = pd.DataFrame(
        [
            {
                "place_id": "P_HOTEL_CHAIN",
                "name": "Palm Beach Tan Hotel",
                "query": "tanning salon",
                "type": "Tanning salon",
                "subtypes": "Tanning salon, Hotel",
                "phone": "4045550160",
                "website": "https://www.marriott.com/spa",
                "domain": "marriott.com",
                "address": "1 Hotel Way",
                "city": "Atlanta",
                "state_code": "GA",
                "business_status": "OPERATIONAL",
            }
        ]
    )
    tagged = _run_pipeline_to_chains(df, config)
    assert tagged.loc[0, "location_type"] == "multi"
    assert tagged.loc[0, "exclude_reason"] == "not_icp_hotel_or_gym"
