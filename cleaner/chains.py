"""Single vs multi-location and salon-suite tagging (Step 5)."""

import re
from urllib.parse import urlparse

import pandas as pd


_PUNCT_RE = re.compile(r"[^\w\s&]")


def _normalize_for_brand(text: object) -> str:
    cleaned = _PUNCT_RE.sub(" ", str(text or "").lower())
    return " ".join(cleaned.split())


def _brand_matches(
    brand: str, norm_name: str, name_key: str, root_domain: str
) -> bool:
    brand_norm = _normalize_for_brand(brand)
    if not brand_norm:
        return False

    pattern = rf"\b{re.escape(brand_norm)}\b"
    if re.search(pattern, norm_name) or re.search(pattern, name_key):
        return True

    if root_domain:
        brand_slug = brand_norm.replace(" ", "").replace("&", "")
        if len(brand_slug) >= 4:
            host_label = root_domain.split(".")[0]
            segments = re.split(r"[.\-]", root_domain)
            if host_label.startswith(brand_slug) or brand_slug in segments:
                return True

    return False


def _is_chain_flag(val: object) -> bool:
    text = str(val or "").strip().lower()
    return text in {"1", "1.0", "true", "yes"}


def _parse_number(val: object) -> float | None:
    text = str(val or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _has_locations_path(domain_clean: str, website_val: object) -> bool:
    if domain_clean.startswith("locations."):
        return True
    raw = str(website_val or "").strip()
    if not raw:
        return False
    if "://" not in raw:
        raw = f"http://{raw}"
    path = urlparse(raw).path.lower()
    return "/locations/" in path


def tag_chains(businesses_df: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Tag location_type (single | multi | suite) and location_evidence."""
    df = businesses_df.copy()
    if df.empty:
        return df

    req = config["columns"]["required"]
    opt = config["columns"]["optional"]

    place_id_col = req["place_id"]
    name_col = req["name"]
    website_col = req["website"]
    chain_flag_col = opt.get("chain_flag")
    ci_emp_col = opt.get("ci_employees")

    shared_domains = {d.lower() for d in config.get("shared_domains", [])}
    chain_brands = [str(b) for b in config.get("chain_brands", [])]
    suite_brands = [str(b) for b in config.get("suite_brands", [])]
    max_employees = float(config["icp"]["max_employees"])

    # Rule 2: Count distinct place_ids per root_domain across the whole input
    # Only when website_kind == "own", root_domain is non-blank, and not in shared_domains
    own_mask = (
        (df["website_kind"] == "own")
        & (df["root_domain"].astype(str).str.strip() != "")
        & (~df["root_domain"].astype(str).str.lower().isin(shared_domains))
    )
    domain_place_counts: dict[str, int] = (
        df[own_mask]
        .groupby("root_domain")[place_id_col]
        .nunique()
        .to_dict()
    )

    location_types: list[str] = []
    location_evidences: list[str] = []
    exclude_reasons = list(df["exclude_reason"])
    exclude_evidences = list(df["exclude_evidence"])

    for idx, row in df.iterrows():
        pos = df.index.get_loc(idx)
        norm_name = _normalize_for_brand(row.get(name_col, ""))
        name_key = str(row.get("name_key", "") or "").strip().lower()
        root_domain = str(row.get("root_domain", "") or "").strip().lower()
        domain_clean = str(row.get("domain_clean", "") or "").strip().lower()
        website_kind = str(row.get("website_kind", "") or "").strip()
        website_val = row.get(website_col, "")

        # Check salon-suite buildings first
        matched_suite = next(
            (b for b in suite_brands if _brand_matches(b, norm_name, name_key, root_domain)),
            None,
        )
        if matched_suite:
            evidence = f"suite_brand:{matched_suite}"
            location_types.append("suite")
            location_evidences.append(evidence)
            if not exclude_reasons[pos]:
                exclude_reasons[pos] = "salon_suite_building"
                exclude_evidences[pos] = evidence
            continue

        signals: list[str] = []

        # 1. chain_info.chain == 1
        if chain_flag_col and chain_flag_col in df.columns:
            if _is_chain_flag(row.get(chain_flag_col, "")):
                signals.append("chain_info")

        # 2. Same root_domain at 2+ places (own, non-blank, non-shared)
        if (
            website_kind == "own"
            and root_domain
            and root_domain not in shared_domains
            and domain_place_counts.get(root_domain, 0) >= 2
        ):
            signals.append(f"domain_at_{domain_place_counts[root_domain]}_places")

        # 3. Known chain brand
        matched_chain = next(
            (b for b in chain_brands if _brand_matches(b, norm_name, name_key, root_domain)),
            None,
        )
        if matched_chain:
            signals.append(f"known_brand:{matched_chain}")

        # 4. locations. subdomain or /locations/ path
        if _has_locations_path(domain_clean, website_val):
            signals.append("locations_page")

        # 5. Trusted ci_employees > 50
        if row.get("size_source", "") == "company_insights" and ci_emp_col and ci_emp_col in df.columns:
            emp = _parse_number(row.get(ci_emp_col, ""))
            if emp is not None and emp > max_employees:
                signals.append("ci_employees_over_50")

        if signals:
            evidence = "; ".join(signals)
            location_types.append("multi")
            location_evidences.append(evidence)
            if not exclude_reasons[pos]:
                exclude_reasons[pos] = "multi_location"
                exclude_evidences[pos] = evidence
        else:
            location_types.append("single")
            location_evidences.append("")

    df["location_type"] = location_types
    df["location_evidence"] = location_evidences
    df["exclude_reason"] = exclude_reasons
    df["exclude_evidence"] = exclude_evidences
    return df
