"""Website crawler with SHA-1 disk cache (Step 6, source 7)."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
import pandas as pd

from cleaner.software import SoftwareHit, _match_signatures, _pick_best_hit


_SKIP_EXTENSIONS = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".pdf",
    ".css",
    ".js",
    ".ico",
    ".mp4",
    ".mp3",
    ".woff",
    ".woff2",
)


class _LinkExtractor(HTMLParser):
    """Extract (href, link_text) pairs from anchor tags."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._current_href: str | None = None
        self._current_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            attr_dict = dict(attrs)
            href = attr_dict.get("href")
            if href:
                self._current_href = href.strip()
                self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._current_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._current_href is not None:
            text = " ".join("".join(self._current_text).split())
            self.links.append((self._current_href, text))
            self._current_href = None
            self._current_text = []


def _cache_path(cache_dir: Path, url: str) -> Path:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    return cache_dir / f"{digest}.json"


def _read_cache(cache_dir: Path, url: str) -> dict | None:
    path = _cache_path(cache_dir, url)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_cache(cache_dir: Path, url: str, record: dict) -> None:
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        path = _cache_path(cache_dir, url)
        path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _is_captcha_or_block_page(html: str) -> bool:
    lowered = html[:8192].lower()
    markers = (
        "<title>just a moment...</title>",
        "attention required! | cloudflare",
        "cf-browser-verification",
        "verify you are human",
    )
    return any(m in lowered for m in markers)


def _classify_request_exception(exc: Exception) -> str:
    msg = str(exc).lower()
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if "ssl" in msg or "certificate" in msg or "tls" in msg:
        return "ssl_error"
    if "getaddrinfo" in msg or "name or service not known" in msg or "nodename nor servname" in msg or "dns" in msg:
        return "dns_error"
    return "error"


def _do_http_get(
    client: httpx.Client, url: str, max_bytes: int
) -> tuple[str, str, str]:
    """Perform a single GET and return (fetch_status, final_url, html)."""
    resp = client.get(url)
    final_url = str(resp.url)
    status_code = resp.status_code

    if status_code in (403, 429):
        return "blocked", final_url, ""
    if status_code >= 400:
        return f"http_{status_code}", final_url, ""

    content_type = resp.headers.get("content-type", "").lower()
    if content_type and "html" not in content_type and "text/plain" not in content_type:
        return "not_html", final_url, ""

    raw_bytes = resp.content[:max_bytes]
    html = raw_bytes.decode(resp.encoding or "utf-8", errors="replace")
    if _is_captcha_or_block_page(html):
        return "blocked", final_url, ""

    return "ok", final_url, html


def fetch_url(
    url: str,
    cache_dir: Path,
    crawl_cfg: dict,
    refresh: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """Fetch a URL with disk cache, retries, SSL->http fallback. Never raises."""
    if not refresh:
        cached = _read_cache(cache_dir, url)
        if cached is not None:
            cached["from_cache"] = True
            return cached

    timeout = float(crawl_cfg.get("timeout_seconds", 10))
    retries = int(crawl_cfg.get("retries", 2))
    max_redirects = int(crawl_cfg.get("max_redirects", 5))
    max_bytes = int(crawl_cfg.get("max_bytes", 2097152))
    user_agent = str(crawl_cfg.get("user_agent", "Mozilla/5.0"))

    headers = {"User-Agent": user_agent}
    status = "error"
    final_url = url
    html = ""

    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            max_redirects=max_redirects,
            headers=headers,
            transport=transport,
        ) as client:
            ssl_retried_http = False
            attempts = retries + 1
            current_url = url
            for _ in range(attempts):
                try:
                    status, final_url, html = _do_http_get(client, current_url, max_bytes)
                    break
                except Exception as exc:
                    status = _classify_request_exception(exc)
                    if status == "ssl_error" and not ssl_retried_http and current_url.startswith("https://"):
                        ssl_retried_http = True
                        current_url = "http://" + current_url[len("https://") :]
                        try:
                            status, final_url, html = _do_http_get(client, current_url, max_bytes)
                            break
                        except Exception as http_exc:
                            status = _classify_request_exception(http_exc)
                            break
    except Exception as exc:
        status = _classify_request_exception(exc)

    record = {
        "url": url,
        "fetch_status": status,
        "final_url": final_url,
        "html": html,
    }
    _write_cache(cache_dir, url, record)
    record["from_cache"] = False
    return record


def find_booking_links(
    homepage_html: str,
    base_url: str,
    booking_words: list[str],
    max_links: int = 2,
) -> list[str]:
    """Extract up to max_links internal URLs matching booking_words."""
    if not homepage_html:
        return []
    parser = _LinkExtractor()
    try:
        parser.feed(homepage_html)
    except Exception:
        return []

    base_host = urlparse(base_url).netloc.lower()
    if base_host.startswith("www."):
        base_host = base_host[4:]

    words = [w.lower() for w in booking_words]
    selected: list[str] = []
    seen: set[str] = set()

    for href, link_text in parser.links:
        lower_href = href.lower()
        if lower_href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        abs_url = urljoin(base_url, href).split("#")[0]
        parsed = urlparse(abs_url)
        if parsed.scheme not in {"http", "https"}:
            continue
        link_host = parsed.netloc.lower()
        if link_host.startswith("www."):
            link_host = link_host[4:]
        if link_host != base_host:
            continue
        if parsed.path.lower().endswith(_SKIP_EXTENSIONS):
            continue
        if abs_url == base_url or abs_url in seen:
            continue

        haystack = f"{abs_url.lower()} {link_text.lower()}"
        if any(w in haystack for w in words):
            seen.add(abs_url)
            selected.append(abs_url)
            if len(selected) >= max_links:
                break

    return selected


def _normalize_start_url(website_val: object) -> str:
    raw = str(website_val or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        return f"https://{raw}"
    return raw


def _crawl_one_site(
    start_url: str,
    config: dict,
    cache_dir: Path,
    refresh: bool,
    transport: httpx.BaseTransport | None,
) -> dict:
    crawl_cfg = config["crawl"]
    signatures = config.get("signatures", {})
    booking_words = [str(w) for w in crawl_cfg.get("booking_words", [])]
    max_links = int(crawl_cfg.get("max_internal_links", 2))

    pages_fetched = 0
    cache_hits = 0

    home = fetch_url(start_url, cache_dir, crawl_cfg, refresh=refresh, transport=transport)
    pages_fetched += 1
    if home.get("from_cache"):
        cache_hits += 1

    fetch_status = home["fetch_status"]
    hits: list[SoftwareHit] = []

    if fetch_status == "ok":
        for label, group in _match_signatures(home["html"], signatures):
            hits.append(SoftwareHit(source="crawl", label=label, group=group, evidence=home["final_url"]))

        if not hits:
            internal_links = find_booking_links(
                home["html"], home["final_url"], booking_words, max_links=max_links
            )
            for link_url in internal_links:
                sub = fetch_url(link_url, cache_dir, crawl_cfg, refresh=refresh, transport=transport)
                pages_fetched += 1
                if sub.get("from_cache"):
                    cache_hits += 1
                if sub["fetch_status"] == "ok":
                    for label, group in _match_signatures(sub["html"], signatures):
                        hits.append(
                            SoftwareHit(
                                source="crawl", label=label, group=group, evidence=sub["final_url"]
                            )
                        )
                    if hits:
                        break

    return {
        "fetch_status": fetch_status,
        "hits": hits,
        "final_url": home["final_url"],
        "pages_fetched": pages_fetched,
        "cache_hits": cache_hits,
    }


def crawl_websites(
    df: pd.DataFrame,
    config: dict,
    cache_dir: Path = Path("cache"),
    refresh: bool = False,
    no_crawl: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Crawl eligible businesses (needs_crawl=True, not excluded) and update software/group."""
    out = df.copy()
    if "fetch_status" not in out.columns:
        out["fetch_status"] = ""

    crawl_stats = {
        "sites_attempted": 0,
        "pages_fetched": 0,
        "cache_hits": 0,
        "fetch_status_counts": {},
    }
    if out.empty or no_crawl:
        return out, crawl_stats

    website_col = config["columns"]["required"]["website"]
    max_parallel = int(config["crawl"].get("max_parallel", 10))

    target_indices = [
        idx
        for idx, row in out.iterrows()
        if bool(row.get("needs_crawl", False)) and not str(row.get("exclude_reason", "") or "").strip()
    ]
    if not target_indices:
        return out, crawl_stats

    results: dict[object, dict] = {}
    with ThreadPoolExecutor(max_workers=max_parallel) as pool:
        futures = {}
        for idx in target_indices:
            start_url = _normalize_start_url(out.loc[idx, website_col])
            if not start_url:
                continue
            fut = pool.submit(_crawl_one_site, start_url, config, cache_dir, refresh, transport)
            futures[fut] = idx

        for fut in as_completed(futures):
            idx = futures[fut]
            try:
                results[idx] = fut.result()
            except Exception:
                results[idx] = {
                    "fetch_status": "error",
                    "hits": [],
                    "final_url": "",
                    "pages_fetched": 0,
                    "cache_hits": 0,
                }

    for idx, res in results.items():
        crawl_stats["sites_attempted"] += 1
        crawl_stats["pages_fetched"] += res["pages_fetched"]
        crawl_stats["cache_hits"] += res["cache_hits"]
        fs = res["fetch_status"]
        crawl_stats["fetch_status_counts"][fs] = crawl_stats["fetch_status_counts"].get(fs, 0) + 1

        out.loc[idx, "fetch_status"] = fs
        out.loc[idx, "needs_crawl"] = False

        hits: list[SoftwareHit] = res["hits"]
        if hits:
            comp_hit = next((h for h in hits if h.group == "competitor"), None)
            chosen = comp_hit if comp_hit is not None else _pick_best_hit(hits)
            assert chosen is not None
            out.loc[idx, "software"] = chosen.label
            out.loc[idx, "software_source"] = "crawl"
            out.loc[idx, "software_evidence"] = chosen.evidence
            out.loc[idx, "group"] = chosen.group
            existing_all = str(out.loc[idx, "software_all"] or "").strip()
            seen = [s.strip() for s in existing_all.split(";") if s.strip()]
            for h in hits:
                if h.label not in seen:
                    seen.append(h.label)
            out.loc[idx, "software_all"] = "; ".join(seen)
            if chosen.group == "competitor" and not str(out.loc[idx, "exclude_reason"] or "").strip():
                out.loc[idx, "exclude_reason"] = "competitor_user"
                out.loc[idx, "exclude_evidence"] = chosen.evidence
        elif fs == "ok":
            out.loc[idx, "software"] = "none_found"
            out.loc[idx, "software_source"] = "crawl"
            out.loc[idx, "software_evidence"] = res["final_url"]
            out.loc[idx, "group"] = "B"
        else:
            out.loc[idx, "software"] = "unknown"
            out.loc[idx, "software_source"] = "crawl_failed"
            out.loc[idx, "software_evidence"] = fs
            out.loc[idx, "group"] = "unknown"

    return out, crawl_stats
