"""Tests for cleaner/software.py (Step 6, sources 1-6)."""

from pathlib import Path

import pandas as pd

from cleaner.chains import tag_chains
from cleaner.clean import clean_businesses
from cleaner.collapse import collapse_businesses
from cleaner.icp import check_icp
from cleaner.load import load_and_merge
from cleaner.software import detect_software
from cleaner.validate import load_config, validate_inputs

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config.yaml"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _run_to_software(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    cleaned = clean_businesses(df, config)
    icp = check_icp(cleaned, config)
    chains = tag_chains(icp, config)
    return detect_software(chains, config)


def _base_row(**overrides) -> dict:
    row = {
        "place_id": "P1",
        "name": "Test Salon",
        "query": "hair salon",
        "type": "Hair salon",
        "subtypes": "Hair salon",
        "phone": "4045550100",
        "website": "https://testsalon.com",
        "domain": "testsalon.com",
        "address": "1 Main St",
        "city": "Atlanta",
        "state_code": "GA",
        "business_status": "OPERATIONAL",
        "booking_appointment_link": "",
        "order_links": "",
        "reservation_links": "",
        "website.builtwith.Widgets": "",
        "website.builtwith.Payment": "",
        "website.builtwith.UnrelatedCategory": "",
    }
    row.update(overrides)
    return row


def test_software_on_fixtures():
    config, file_frames, _ = validate_inputs(FIXTURES_DIR, CONFIG_PATH)
    merged = load_and_merge(file_frames, config)
    businesses, _, _ = collapse_businesses(merged, config)
    result = _run_to_software(businesses, config)

    # dashboard.boulevard.io in booking_appointment_link -> Boulevard (Group A)
    velvet = result[result["place_id"] == "ChIJ_FAKE_008"].iloc[0]
    assert velvet["software"] == "Boulevard"
    assert velvet["group"] == "A"
    assert velvet["software_source"] == "booking_link"

    # mysite.vagaro.com as website -> Vagaro (Group A)
    vagaro = result[result["place_id"] == "ChIJ_FAKE_012"].iloc[0]
    assert vagaro["software"] == "Vagaro"
    assert vagaro["group"] == "A"
    assert vagaro["software_source"] == "website"

    # name.glossgenius.com -> competitor, excluded as competitor_user
    gloss = result[result["place_id"] == "ChIJ_FAKE_014"].iloc[0]
    assert gloss["software"] == "GlossGenius"
    assert gloss["group"] == "competitor"
    assert gloss["exclude_reason"] == "competitor_user"

    # BuiltWith Payment = "Square" only -> square_payments_only
    sq_pay = result[result["place_id"] == "ChIJ_FAKE_015"].iloc[0]
    assert sq_pay["software"] == "Square (payments only)"
    assert sq_pay["group"] == "square_payments_only"
    assert sq_pay["software_source"] == "builtwith_payment"

    # No website -> unknown, does NOT need crawl
    nosite = result[result["place_id"] == "ChIJ_FAKE_009"].iloc[0]
    assert nosite["group"] == "unknown"
    assert bool(nosite["needs_crawl"]) is False

    # Own website with no tool found -> unknown (never Group B before crawl), needs_crawl=True
    aurora = result[result["place_id"] == "ChIJ_FAKE_001"].iloc[0]
    assert aurora["group"] == "unknown"
    assert bool(aurora["needs_crawl"]) is True


def test_source_priority_and_group_a_beats_other():
    config = load_config(CONFIG_PATH)
    df = pd.DataFrame(
        [
            # booking_link (source 2) beats order_links (source 3)
            _base_row(
                place_id="P_PRIO",
                booking_appointment_link="https://www.vagaro.com/test",
                order_links="https://www.fresha.com/test",
            ),
            # Within same source (order_links), Group A (Square) beats Other (Booksy)
            _base_row(
                place_id="P_WITHIN",
                order_links="https://test.booksy.com, https://app.squareup.com/appointments/book/test",
            ),
            # reservation_links (source 4)
            _base_row(
                place_id="P_RES",
                reservation_links="https://test.zenoti.com/book",
            ),
            # BuiltWith category (source 5)
            _base_row(
                place_id="P_BW",
                **{"website.builtwith.Widgets": "Mindbody"},
            ),
            # Unrelated BuiltWith category must be ignored
            _base_row(
                place_id="P_BW_IGN",
                **{"website.builtwith.UnrelatedCategory": "Mindbody"},
            ),
        ]
    )
    res = _run_to_software(df, config)

    assert res.loc[0, "software"] == "Vagaro"
    assert res.loc[0, "software_source"] == "booking_link"

    assert res.loc[1, "software"] == "Square"
    assert res.loc[1, "group"] == "A"

    assert res.loc[2, "software"] == "Other"
    assert res.loc[2, "group"] == "B"
    assert res.loc[2, "software_source"] == "reservation_links"

    assert res.loc[3, "software"] == "Mindbody"
    assert res.loc[3, "software_source"] == "builtwith"

    assert res.loc[4, "group"] == "unknown"
    assert bool(res.loc[4, "needs_crawl"]) is True


def test_competitor_and_conflict_flag():
    config = load_config(CONFIG_PATH)
    df = pd.DataFrame(
        [
            # Competitor in booking_link + BuiltWith has Vagaro -> competitor wins, conflict=True
            _base_row(
                place_id="P_COMP",
                website="https://comp.com",
                domain="comp.com",
                booking_appointment_link="https://www.styleseat.com/m/test",
                **{"website.builtwith.Widgets": "vagaro.com"},
            ),
            # Boulevard in booking_link + Mindbody in BuiltWith -> Boulevard wins, conflict=True
            _base_row(
                place_id="P_CONF",
                website="https://conf.com",
                domain="conf.com",
                booking_appointment_link="https://joinblvd.com/test",
                **{"website.builtwith.Widgets": "Mindbody"},
            ),
        ]
    )
    res = _run_to_software(df, config)

    assert res.loc[0, "software"] == "StyleSeat"
    assert res.loc[0, "group"] == "competitor"
    assert res.loc[0, "exclude_reason"] == "competitor_user"
    assert bool(res.loc[0, "software_conflict"]) is True

    assert res.loc[1, "software"] == "Boulevard"
    assert res.loc[1, "software_source"] == "booking_link"
    assert bool(res.loc[1, "software_conflict"]) is True
    assert "Boulevard" in res.loc[1, "software_all"]
    assert "Mindbody" in res.loc[1, "software_all"]
