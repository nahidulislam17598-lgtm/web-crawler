"""Tests for cleaner/crawl.py (mocked, no real internet)."""

from pathlib import Path

import httpx
import pandas as pd

from cleaner.chains import tag_chains
from cleaner.clean import clean_businesses
from cleaner.crawl import crawl_websites
from cleaner.icp import check_icp
from cleaner.software import detect_software
from cleaner.validate import load_config

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config.yaml"
HTML_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "html"


def _make_single_df(url: str, place_id: str = "P1") -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "place_id": place_id,
                "name": "Test Salon",
                "query": "hair salon",
                "type": "Hair salon",
                "subtypes": "Hair salon",
                "phone": "4045550100",
                "website": url,
                "domain": url.replace("https://", "").replace("http://", "").split("/")[0],
                "address": "1 Main St",
                "city": "Atlanta",
                "state_code": "GA",
                "business_status": "OPERATIONAL",
            }
        ]
    )


def _prep_for_crawl(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    cleaned = clean_businesses(df, config)
    icp = check_icp(cleaned, config)
    chains = tag_chains(icp, config)
    return detect_software(chains, config)


def test_timeout_becomes_unknown_never_b(tmp_path):
    config = load_config(CONFIG_PATH)
    df = _prep_for_crawl(_make_single_df("https://slowsalon.com"), config)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    res, stats = crawl_websites(
        df, config, cache_dir=tmp_path / "cache", transport=httpx.MockTransport(handler)
    )
    assert res.loc[0, "fetch_status"] == "timeout"
    assert res.loc[0, "group"] == "unknown"
    assert res.loc[0, "software"] == "unknown"
    assert stats["fetch_status_counts"]["timeout"] == 1


def test_cache_hit_on_second_call_and_refresh(tmp_path):
    config = load_config(CONFIG_PATH)
    html = (HTML_FIXTURES / "vagaro_iframe.html").read_text(encoding="utf-8")
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    transport = httpx.MockTransport(handler)
    cache_dir = tmp_path / "cache"

    df1 = _prep_for_crawl(_make_single_df("https://cachedsalon.com"), config)
    res1, stats1 = crawl_websites(df1, config, cache_dir=cache_dir, transport=transport)
    assert res1.loc[0, "software"] == "Vagaro"
    assert call_count == 1
    assert stats1["cache_hits"] == 0

    # Second call should hit disk cache, NOT transport
    df2 = _prep_for_crawl(_make_single_df("https://cachedsalon.com"), config)
    res2, stats2 = crawl_websites(df2, config, cache_dir=cache_dir, transport=transport)
    assert res2.loc[0, "software"] == "Vagaro"
    assert call_count == 1
    assert stats2["cache_hits"] == 1

    # With refresh=True, transport is called again
    df3 = _prep_for_crawl(_make_single_df("https://cachedsalon.com"), config)
    res3, stats3 = crawl_websites(
        df3, config, cache_dir=cache_dir, refresh=True, transport=transport
    )
    assert res3.loc[0, "software"] == "Vagaro"
    assert call_count == 2
    assert stats3["cache_hits"] == 0


def test_html_fixtures_detection(tmp_path):
    config = load_config(CONFIG_PATH)
    cases = [
        ("https://vagaro-site.com", "vagaro_iframe.html", "Vagaro", "A"),
        ("https://mindbody-site.com", "mindbody_script.html", "Mindbody", "A"),
        ("https://boulevard-site.com", "boulevard_href.html", "Boulevard", "A"),
        ("https://plain-site.com", "no_software.html", "none_found", "B"),
    ]
    pages = {url: (HTML_FIXTURES / fname).read_text(encoding="utf-8") for url, fname, _, _ in cases}

    def handler(request: httpx.Request) -> httpx.Response:
        body = pages[str(request.url).rstrip("/")]
        return httpx.Response(200, text=body, headers={"content-type": "text/html"})

    df = pd.concat(
        [_make_single_df(url, place_id=f"P_{i}") for i, (url, _, _, _) in enumerate(cases)],
        ignore_index=True,
    )
    prepped = _prep_for_crawl(df, config)
    res, _ = crawl_websites(
        prepped,
        config,
        cache_dir=tmp_path / "cache",
        transport=httpx.MockTransport(handler),
    )

    for i, (_, _, expected_sw, expected_grp) in enumerate(cases):
        assert res.loc[i, "software"] == expected_sw
        assert res.loc[i, "group"] == expected_grp
        assert res.loc[i, "fetch_status"] == "ok"


def test_internal_booking_link_followed(tmp_path):
    config = load_config(CONFIG_PATH)
    home_html = '<html><body><a href="/book-now">Book Appointment</a></body></html>'
    book_html = (HTML_FIXTURES / "vagaro_iframe.html").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/book-now":
            return httpx.Response(200, text=book_html, headers={"content-type": "text/html"})
        return httpx.Response(200, text=home_html, headers={"content-type": "text/html"})

    df = _prep_for_crawl(_make_single_df("https://twostepsalon.com"), config)
    res, stats = crawl_websites(
        df, config, cache_dir=tmp_path / "cache", transport=httpx.MockTransport(handler)
    )
    assert res.loc[0, "software"] == "Vagaro"
    assert res.loc[0, "group"] == "A"
    assert "/book-now" in res.loc[0, "software_evidence"]
    assert stats["pages_fetched"] == 2


def test_ssl_error_retries_http_and_blocked_403(tmp_path):
    config = load_config(CONFIG_PATH)
    mindbody_html = (HTML_FIXTURES / "mindbody_script.html").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "sslfallback.com":
            if request.url.scheme == "https":
                raise httpx.ConnectError("SSL: CERTIFICATE_VERIFY_FAILED", request=request)
            return httpx.Response(200, text=mindbody_html, headers={"content-type": "text/html"})
        return httpx.Response(403, text="Forbidden", headers={"content-type": "text/html"})

    df = pd.concat(
        [
            _make_single_df("https://sslfallback.com", place_id="P_SSL"),
            _make_single_df("https://blockedsalon.com", place_id="P_403"),
        ],
        ignore_index=True,
    )
    prepped = _prep_for_crawl(df, config)
    res, _ = crawl_websites(
        prepped, config, cache_dir=tmp_path / "cache", transport=httpx.MockTransport(handler)
    )
    assert res.loc[0, "fetch_status"] == "ok"
    assert res.loc[0, "software"] == "Mindbody"

    assert res.loc[1, "fetch_status"] == "blocked"
    assert res.loc[1, "group"] == "unknown"
