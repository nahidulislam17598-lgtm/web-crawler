"""Tests for cleaner/clean.py (Step 3)."""

from pathlib import Path

from cleaner.clean import (
    build_name_key,
    clean_businesses,
    clean_phone,
    classify_website_kind,
    extract_domain_clean,
    extract_root_domain,
)
from cleaner.collapse import collapse_businesses
from cleaner.load import load_and_merge
from cleaner.validate import load_config, validate_inputs

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config.yaml"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_clean_phone_formats():
    assert clean_phone("+1 678-378-0364") == ("6783780364", True)
    assert clean_phone("16783780364") == ("6783780364", True)
    assert clean_phone("4045550101") == ("4045550101", True)
    assert clean_phone("12345") == ("12345", False)
    assert clean_phone("") == ("", False)


def test_domain_and_root_domain():
    dc = extract_domain_clean("", "https://www.LuxSunlessTans.glossgenius.com/book")
    assert dc == "luxsunlesstans.glossgenius.com"
    assert extract_root_domain(dc) == "glossgenius.com"
    assert extract_domain_clean("", "") == ""
    assert extract_root_domain("") == ""


def test_website_kind_classification():
    social = {"facebook.com", "instagram.com", "linktr.ee", "tiktok.com"}
    booking = {"vagaro.com", "glossgenius.com"}

    assert classify_website_kind("", "", "", social, booking) == "none"
    assert (
        classify_website_kind(
            "https://instagram.com/salon", "instagram.com", "instagram.com", social, booking
        )
        == "social"
    )
    assert (
        classify_website_kind(
            "https://mysite.vagaro.com", "mysite.vagaro.com", "vagaro.com", social, booking
        )
        == "booking_page"
    )
    assert (
        classify_website_kind(
            "https://aurorahair.example.com",
            "aurorahair.example.com",
            "example.com",
            social,
            booking,
        )
        == "own"
    )


def test_build_name_key():
    stopwords = {"llc", "inc", "the", "salon", "spa", "studio", "nails", "nail", "bar", "atlanta", "ga", "best"}
    assert build_name_key("The Best Hair Salon (Midtown) LLC", stopwords) == "hair"
    assert build_name_key("Peachtree Nail Bar - Atlanta, GA", stopwords) == "peachtree"


def test_clean_businesses_on_fixtures():
    config, file_frames, _ = validate_inputs(FIXTURES_DIR, CONFIG_PATH)
    merged = load_and_merge(file_frames, config)
    businesses, _, _ = collapse_businesses(merged, config)
    cleaned = clean_businesses(businesses, config)

    closed = cleaned[cleaned["place_id"] == "ChIJ_FAKE_002"].iloc[0]
    assert closed["exclude_reason"] == "closed"

    vagaro = cleaned[cleaned["place_id"] == "ChIJ_FAKE_012"].iloc[0]
    assert vagaro["website_kind"] == "booking_page"
    assert vagaro["root_domain"] == "vagaro.com"

    nosite = cleaned[cleaned["place_id"] == "ChIJ_FAKE_009"].iloc[0]
    assert nosite["website_kind"] == "none"
    assert nosite["root_domain"] == ""
