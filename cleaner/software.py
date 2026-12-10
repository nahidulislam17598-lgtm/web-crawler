"""Booking software detection from Maps links and BuiltWith (Step 6, sources 1-6)."""

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class SoftwareHit:
    source: str
    label: str
    group: str
    evidence: str


def _match_signatures(text: str, signatures: dict) -> list[tuple[str, str]]:
    """Return all (label, group) pairs matching text (case-insensitive)."""
    lowered = text.lower()
    hits: list[tuple[str, str]] = []
    for label, spec in signatures.items():
        group = str(spec["group"])
        for pattern in spec.get("matches", []):
            if str(pattern).lower() in lowered:
                hits.append((label, group))
                break
    return hits


def _scan_url_source(
    source_name: str, raw_value: object, signatures: dict, split_commas: bool = False
) -> list[SoftwareHit]:
    text = str(raw_value or "").strip()
    if not text:
        return []
    parts = [p.strip() for p in text.split(",")] if split_commas else [text]
    hits: list[SoftwareHit] = []
    for part in parts:
        if not part:
            continue
        for label, group in _match_signatures(part, signatures):
            hits.append(SoftwareHit(source=source_name, label=label, group=group, evidence=part))
    return hits


def _get_builtwith_columns(df: pd.DataFrame, config: dict) -> list[str]:
    prefixes = tuple(config["columns"].get("builtwith_prefixes", []))
    categories = {c.lower() for c in config.get("builtwith_categories", [])}
    matched: list[str] = []
    for col in df.columns:
        for prefix in prefixes:
            if col.startswith(prefix):
                cat = col[len(prefix) :].strip().lower()
                if cat in categories:
                    matched.append(col)
                break
    return matched


def _scan_builtwith(row: pd.Series, bw_cols: list[str], signatures: dict) -> list[SoftwareHit]:
    hits: list[SoftwareHit] = []
    for col in bw_cols:
        val = str(row.get(col, "") or "").strip()
        if not val:
            continue
        for label, group in _match_signatures(val, signatures):
            hits.append(
                SoftwareHit(source="builtwith", label=label, group=group, evidence=f"{col}={val}")
            )
    return hits


def _scan_builtwith_payment(row: pd.Series, payment_col: str) -> list[SoftwareHit]:
    val = str(row.get(payment_col, "") or "").strip()
    if not val:
        return []
    if "square" in val.lower():
        return [
            SoftwareHit(
                source="builtwith_payment",
                label="Square (payments only)",
                group="square_payments_only",
                evidence=f"{payment_col}={val}",
            )
        ]
    return []


def _pick_best_hit(hits: list[SoftwareHit]) -> SoftwareHit | None:
    if not hits:
        return None
    # Group A beats Other (B) within the same source
    for hit in hits:
        if hit.group == "A":
            return hit
    return hits[0]


def detect_software(businesses_df: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Detect booking software from sources 1-6 (without crawling)."""
    df = businesses_df.copy()
    if df.empty:
        return df

    req = config["columns"]["required"]
    opt = config["columns"]["optional"]

    website_col = req["website"]
    booking_col = opt.get("booking_link")
    order_col = opt.get("order_links")
    reservation_col = opt.get("reservation_links")

    signatures = config.get("signatures", {})
    bw_cols = _get_builtwith_columns(df, config)
    payment_col = str(config.get("builtwith_payment_column", "website.builtwith.Payment"))
    square_payments_as_a = bool(config.get("square_payments_counts_as_A", False))

    softwares: list[str] = []
    sources: list[str] = []
    evidences: list[str] = []
    all_tools: list[str] = []
    groups: list[str] = []
    conflicts: list[bool] = []
    needs_crawl: list[bool] = []
    exclude_reasons = list(df["exclude_reason"])
    exclude_evidences = list(df["exclude_evidence"])

    for idx, row in df.iterrows():
        pos = df.index.get_loc(idx)
        website_kind = str(row.get("website_kind", "") or "").strip()

        hits_1_4: list[SoftwareHit] = []
        # 1. website (booking-page websites)
        if website_kind == "booking_page":
            hits_1_4.extend(_scan_url_source("website", row.get(website_col, ""), signatures))
        # 2. booking_link
        if booking_col and booking_col in df.columns:
            hits_1_4.extend(_scan_url_source("booking_link", row.get(booking_col, ""), signatures))
        # 3. order_links (comma-separated)
        if order_col and order_col in df.columns:
            hits_1_4.extend(
                _scan_url_source("order_links", row.get(order_col, ""), signatures, split_commas=True)
            )
        # 4. reservation_links
        if reservation_col and reservation_col in df.columns:
            hits_1_4.extend(
                _scan_url_source("reservation_links", row.get(reservation_col, ""), signatures)
            )

        # 5. BuiltWith categories
        hits_5 = _scan_builtwith(row, bw_cols, signatures)

        # 6. BuiltWith Payment
        hits_6 = (
            _scan_builtwith_payment(row, payment_col) if payment_col in df.columns else []
        )

        # Collect distinct tool labels seen
        seen_labels: list[str] = []
        for h in [*hits_1_4, *hits_5, *hits_6]:
            if h.label not in seen_labels:
                seen_labels.append(h.label)
        all_tools.append("; ".join(seen_labels))

        # Check conflict between sources 1-4 and BuiltWith (source 5)
        labels_1_4 = {h.label for h in hits_1_4}
        labels_5 = {h.label for h in hits_5}
        has_conflict = bool(labels_1_4 and labels_5 and not labels_1_4.intersection(labels_5))
        conflicts.append(has_conflict)

        # Decision:
        # 1. Competitor in sources 1-4 -> competitor
        competitor_hit = next((h for h in hits_1_4 if h.group == "competitor"), None)
        if competitor_hit is not None:
            chosen = competitor_hit
        elif hits_1_4:
            # Trust order 1 -> 4; pick first source with hits, Group A beats Other
            first_source = hits_1_4[0].source
            same_source_hits = [h for h in hits_1_4 if h.source == first_source]
            chosen = _pick_best_hit(same_source_hits)
        elif hits_5:
            chosen = _pick_best_hit(hits_5)
        elif hits_6:
            chosen = hits_6[0]
        else:
            chosen = None

        if chosen is not None:
            softwares.append(chosen.label)
            sources.append(chosen.source)
            evidences.append(chosen.evidence)
            group = chosen.group
            if group == "square_payments_only" and square_payments_as_a:
                group = "A"
            groups.append(group)
            needs_crawl.append(False)
            if group == "competitor" and not exclude_reasons[pos]:
                exclude_reasons[pos] = "competitor_user"
                exclude_evidences[pos] = chosen.evidence
        else:
            softwares.append("unknown")
            sources.append("none")
            evidences.append("")
            groups.append("unknown")
            needs_crawl.append(website_kind == "own")

    df["software"] = softwares
    df["software_source"] = sources
    df["software_evidence"] = evidences
    df["software_all"] = all_tools
    df["group"] = groups
    df["software_conflict"] = conflicts
    df["needs_crawl"] = needs_crawl
    df["exclude_reason"] = exclude_reasons
    df["exclude_evidence"] = exclude_evidences
    return df
