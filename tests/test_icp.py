"""Tests for cleaner/icp.py (Step 4)."""

from pathlib import Path

import pandas as pd

from cleaner.clean import clean_businesses
from cleaner.collapse import collapse_businesses
from cleaner.icp import check_icp, evaluate_size_trust
from cleaner.load import load_and_merge
from cleaner.validate import load_config, validate_inputs

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config.yaml"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_icp_on_fixtures():
    config, file_frames, _ = validate_inputs(FIXTURES_DIR, CONFIG_PATH)
    merged = load_and_merge(file_frames, config)
    businesses, _, _ = collapse_businesses(merged, config)
    cleaned = clean_businesses(businesses, config)
    icp = check_icp(cleaned, config)

    # Planet-Fitness-style gym with Tanning salon type -> excluded as not_icp_hotel_or_gym
    gym = icp[icp["place_id"] == "ChIJ_FAKE_003"].iloc[0]
    assert gym["exclude_reason"] == "not_icp_hotel_or_gym"

    # Hotel spa on marriott.com -> excluded as not_icp_hotel_or_gym
    hotel = icp[icp["place_id"] == "ChIJ_FAKE_004"].iloc[0]
    assert hotel["exclude_reason"] == "not_icp_hotel_or_gym"

    # Vagaro, Inc. 1000 employees on booking_page -> untrusted, NOT excluded
    vagaro_ci = icp[icp["place_id"] == "ChIJ_FAKE_012"].iloc[0]
    assert vagaro_ci["size_source"] == "untrusted_company_insights"
    assert vagaro_ci["exclude_reason"] == ""

    # Closed business stays closed (not overwritten by ICP)
    closed = icp[icp["place_id"] == "ChIJ_FAKE_002"].iloc[0]
    assert closed["exclude_reason"] == "closed"

    # Priority: Atlanta = 1, Decatur (GA) = 2
    atl = icp[icp["place_id"] == "ChIJ_FAKE_001"].iloc[0]
    dec = icp[icp["place_id"] == "ChIJ_FAKE_007"].iloc[0]
    assert atl["priority"] == 1
    assert dec["priority"] == 2


def test_exclude_types_checks_main_type_only():
    config = load_config(CONFIG_PATH)
    df = pd.DataFrame(
        [
            {
                "place_id": "P_GYM",
                "name": "Iron Gym",
                "query": "tanning salon",
                "type": "Gym",
                "subtypes": "Gym, Tanning salon",
                "phone": "4045550101",
                "website": "https://irongym.example.com",
                "domain": "irongym.example.com",
                "address": "1 Main St",
                "city": "Atlanta",
                "state_code": "GA",
                "business_status": "OPERATIONAL",
                "reviews": 5,
            },
            {
                "place_id": "P_NAIL_WITH_SUPPLY_SUBTYPE",
                "name": "Glamour Nails",
                "query": "nail salon",
                "type": "Nail salon",
                "subtypes": "Nail salon, Beauty supply store",
                "phone": "4045550102",
                "website": "https://glamournails.example.com",
                "domain": "glamournails.example.com",
                "address": "2 Main St",
                "city": "Atlanta",
                "state_code": "GA",
                "business_status": "OPERATIONAL",
                "reviews": 5,
            },
        ]
    )
    cleaned = clean_businesses(df, config)
    icp = check_icp(cleaned, config)

    # Main type = Gym -> excluded
    assert icp.loc[0, "exclude_reason"] == "not_icp_category"
    # Main type = Nail salon, Beauty supply store only in subtypes -> NOT excluded
    assert icp.loc[1, "exclude_reason"] == ""
    assert bool(icp.loc[1, "possible_solo"]) is True


def test_trusted_size_over_50_excluded():
    config = load_config(CONFIG_PATH)
    df = pd.DataFrame(
        [
            {
                "place_id": "P_BIG",
                "name": "Mega Salon",
                "query": "hair salon",
                "type": "Hair salon",
                "subtypes": "Hair salon",
                "phone": "4045550199",
                "website": "https://megasalon.example.com",
                "domain": "megasalon.example.com",
                "address": "99 Main St",
                "city": "Atlanta",
                "state_code": "GA",
                "business_status": "OPERATIONAL",
                "company_insights.name": "Mega Salon Group",
                "company_insights.employees": 200,
                "reviews": 50,
            }
        ]
    )
    cleaned = clean_businesses(df, config)
    icp = check_icp(cleaned, config)
    assert icp.loc[0, "size_source"] == "company_insights"
    assert icp.loc[0, "exclude_reason"] == "size_over_50"


def test_evaluate_size_trust_helper():
    platforms = ["vagaro", "square", "wix"]
    assert evaluate_size_trust("Vagaro, Inc.", 1000, "own", platforms) == (
        "untrusted_company_insights",
        1000.0,
    )
    assert evaluate_size_trust("Some Salon", 25, "booking_page", platforms) == (
        "untrusted_company_insights",
        25.0,
    )
    assert evaluate_size_trust("Some Salon", 25, "own", platforms) == (
        "company_insights",
        25.0,
    )
    assert evaluate_size_trust("Some Salon", "", "own", platforms) == ("none", None)
