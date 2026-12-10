"""Clean business fields: phone, domain, website_kind, name_key, status (Step 3)."""

import re
from urllib.parse import urlparse

import pandas as pd
import tldextract


_TLD_EXTRACT = tldextract.TLDExtract(suffix_list_urls=())
_BRACKET_RE = re.compile(r"[\(\[\{].*?[\)\]\}]")
_PUNCT_RE = re.compile(r"[^\w\s]")


def clean_phone(raw_phone: object) -> tuple[str, bool]:
    """Extract digits, drop leading 1 on 11-digit US numbers, validate 10 digits."""
    digits = re.sub(r"\D", "", str(raw_phone or ""))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits, len(digits) == 10


def extract_domain_clean(domain_val: object, website_val: object) -> str:
    """Return lowercase host without leading www., preferring domain then website."""
    raw = str(domain_val or "").strip()
    if not raw:
        raw = str(website_val or "").strip()
    if not raw:
        return ""

    if "://" not in raw:
        parsed = urlparse(f"http://{raw}")
    else:
        parsed = urlparse(raw)

    host = (parsed.netloc or parsed.path.split("/")[0]).lower().strip()
    host = host.split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host


def extract_root_domain(domain_clean: str) -> str:
    """Return registered domain via tldextract; blank stays blank."""
    if not domain_clean:
        return ""
    ext = _TLD_EXTRACT(domain_clean)
    if ext.domain and ext.suffix:
        return f"{ext.domain}.{ext.suffix}"
    return domain_clean


def classify_website_kind(
    website_val: object,
    domain_clean: str,
    root_domain: str,
    social_domains: set[str],
    booking_platform_domains: set[str],
) -> str:
    """Classify website into none | social | booking_page | own."""
    if not str(website_val or "").strip() and not domain_clean:
        return "none"
    if not str(website_val or "").strip():
        return "none"
    if root_domain in social_domains or domain_clean in social_domains:
        return "social"
    if root_domain in booking_platform_domains:
        return "booking_page"
    return "own"


def build_name_key(name_val: object, stopwords: set[str]) -> str:
    """Normalize business name: lowercase, strip brackets/punctuation, drop stopwords."""
    text = str(name_val or "").lower()
    text = _BRACKET_RE.sub(" ", text)
    text = _PUNCT_RE.sub(" ", text)
    tokens = [tok for tok in text.split() if tok and tok not in stopwords]
    return " ".join(tokens)


def clean_businesses(businesses_df: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Apply Step 3 cleaning and closed-business exclusion."""
    df = businesses_df.copy()
    if df.empty:
        return df

    req = config["columns"]["required"]
    opt = config["columns"]["optional"]

    phone_col = req["phone"]
    domain_col = req["domain"]
    website_col = req["website"]
    name_col = req["name"]
    status_col = opt.get("business_status")

    social_domains = {d.lower() for d in config.get("social_domains", [])}
    booking_domains = {d.lower() for d in config.get("booking_platform_domains", [])}
    stopwords = {w.lower() for w in config.get("name_stopwords", [])}
    operational_status = str(config.get("operational_status", "OPERATIONAL")).upper()

    phone_results = [clean_phone(v) for v in df[phone_col]]
    df["phone_clean"] = [r[0] for r in phone_results]
    df["phone_valid"] = [r[1] for r in phone_results]

    df["domain_clean"] = [
        extract_domain_clean(d, w) for d, w in zip(df[domain_col], df[website_col])
    ]
    df["root_domain"] = [extract_root_domain(dc) for dc in df["domain_clean"]]
    df["website_kind"] = [
        classify_website_kind(w, dc, rd, social_domains, booking_domains)
        for w, dc, rd in zip(df[website_col], df["domain_clean"], df["root_domain"])
    ]
    df["name_key"] = [build_name_key(n, stopwords) for n in df[name_col]]

    df["exclude_reason"] = ""
    df["exclude_evidence"] = ""

    if status_col and status_col in df.columns:
        statuses = df[status_col].astype(str).str.strip().str.upper()
        closed_mask = statuses != operational_status
        df.loc[closed_mask, "exclude_reason"] = "closed"
        df.loc[closed_mask, "exclude_evidence"] = statuses[closed_mask].map(
            lambda s: f"business_status={s or 'blank'}"
        )

    return df
