"""Tests for cleaner/collapse.py (Step 2)."""

from pathlib import Path

import pandas as pd

from cleaner.collapse import CONTACT_FIELDS, collapse_businesses
from cleaner.load import load_and_merge
from cleaner.validate import load_config, validate_inputs

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config.yaml"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_collapse_fixtures_one_row_per_place_id():
    config, file_frames, _ = validate_inputs(FIXTURES_DIR, CONFIG_PATH)
    merged = load_and_merge(file_frames, config)
    businesses, contacts, stats = collapse_businesses(merged, config)

    assert stats["rows_in"] == 18
    # 18 rows: ChIJ_FAKE_001 has 3 rows, ChIJ_FAKE_008 appears in both files (2 rows) -> 15 unique businesses
    assert stats["businesses_in"] == 15
    assert len(businesses) == 15
    assert businesses["place_id"].is_unique

    # Business appearing in both files keeps both distinct queries joined with ' | '
    velvet = businesses[businesses["place_id"] == "ChIJ_FAKE_008"].iloc[0]
    assert velvet["queries"] == "hair salon Atlanta GA | tanning salon Atlanta GA"
    assert velvet["contact_rows"] == 2

    # Business with 3 contact rows keeps first row business fields and contact_rows=3
    aurora = businesses[businesses["place_id"] == "ChIJ_FAKE_001"].iloc[0]
    assert aurora["contact_rows"] == 3
    assert aurora["name"] == "Aurora Hair Studio"

    # Contacts table keeps all non-blank contact rows for ChIJ_FAKE_001
    aurora_contacts = contacts[contacts["place_id"] == "ChIJ_FAKE_001"]
    assert len(aurora_contacts) == 3
    assert list(contacts.columns) == ["place_id", *CONTACT_FIELDS]


def test_collapse_drops_all_blank_contact_rows():
    config = load_config(CONFIG_PATH)
    df = pd.DataFrame(
        [
            {
                "place_id": "P1",
                "name": "Salon One",
                "query": "hair salon",
                "email": "",
                "email.emails_validator.status": "",
                "full_name": "",
                "title": "",
                "contact_phones": "",
                "contact_linkedin": "",
            },
            {
                "place_id": "P1",
                "name": "Salon One",
                "query": "hair salon",
                "email": "owner@salonone.com",
                "email.emails_validator.status": "RECEIVING",
                "full_name": "Jane Doe",
                "title": "Owner",
                "contact_phones": "",
                "contact_linkedin": "",
            },
            {
                "place_id": "P2",
                "name": "Salon Two",
                "query": "nail salon",
                "email": "",
                "email.emails_validator.status": "",
                "full_name": "",
                "title": "",
                "contact_phones": "",
                "contact_linkedin": "",
            },
        ]
    )
    businesses, contacts, stats = collapse_businesses(df, config)
    assert stats == {"rows_in": 3, "businesses_in": 2}
    assert len(contacts) == 1
    assert contacts.iloc[0]["place_id"] == "P1"
    assert contacts.iloc[0]["email"] == "owner@salonone.com"
    assert "P2" not in set(contacts["place_id"])


def test_collapse_handles_missing_optional_contact_columns():
    config = load_config(CONFIG_PATH)
    df = pd.DataFrame(
        [
            {
                "place_id": "P1",
                "name": "Minimal Salon",
                "query": "hair salon",
            }
        ]
    )
    businesses, contacts, stats = collapse_businesses(df, config)
    assert stats == {"rows_in": 1, "businesses_in": 1}
    assert len(businesses) == 1
    assert contacts.empty
    assert list(contacts.columns) == ["place_id", *CONTACT_FIELDS]
