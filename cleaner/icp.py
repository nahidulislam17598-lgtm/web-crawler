"""ICP filtering, size trust rule, category match, and priority (Step 4)."""

import pandas as pd


def _parse_number(val: object) -> float | None:
    text = str(val or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def evaluate_size_trust(
    ci_name: object,
    ci_employees: object,
    website_kind: str,
    platform_names: list[str],
) -> tuple[str, float | None]:
    """Return (size_source, numeric_employees) using the size trust rule."""
    employees = _parse_number(ci_employees)
    if employees is None:
        return "none", None

    ci_name_lower = str(ci_name or "").strip().lower()
    is_platform = any(p in ci_name_lower for p in platform_names)
    if is_platform or website_kind != "own":
        return "untrusted_company_insights", employees

    return "company_insights", employees


def _find_icp_keyword(type_val: str, subtypes_val: str, keywords: list[str]) -> str:
    combined = f"{type_val} {subtypes_val}".lower()
    for kw in keywords:
        if kw in combined:
            return kw
    return ""


def check_icp(businesses_df: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Apply Step 4 ICP exclusions, size trust rule, category_match, possible_solo, priority."""
    df = businesses_df.copy()
    if df.empty:
        return df

    req = config["columns"]["required"]
    opt = config["columns"]["optional"]

    type_col = req["type"]
    subtypes_col = req["subtypes"]
    city_col = req["city"]
    state_col = req["state_code"]

    ci_name_col = opt.get("ci_name")
    ci_emp_col = opt.get("ci_employees")
    reviews_col = opt.get("reviews")

    exclude_domains = {d.lower() for d in config.get("exclude_domains", [])}
    exclude_types = [t.lower() for t in config.get("exclude_types", [])]
    icp_keywords = [k.lower() for k in config.get("icp_keywords", [])]
    platform_names = [p.lower() for p in config.get("platform_names", [])]

    max_employees = float(config["icp"]["max_employees"])
    min_reviews_solo = float(config["icp"]["min_reviews_solo"])
    priority_city = str(config["priority"]["city"]).strip().lower()
    priority_state = str(config["priority"]["state_code"]).strip().lower()

    size_sources: list[str] = []
    category_matches: list[str] = []
    possible_solos: list[bool] = []
    priorities: list[int] = []
    exclude_reasons = list(df["exclude_reason"])
    exclude_evidences = list(df["exclude_evidence"])

    for idx, row in df.iterrows():
        type_val = str(row.get(type_col, "") or "").strip()
        subtypes_val = str(row.get(subtypes_col, "") or "").strip()
        root_domain = str(row.get("root_domain", "") or "").strip().lower()
        website_kind = str(row.get("website_kind", "") or "").strip()

        ci_name = row.get(ci_name_col, "") if ci_name_col and ci_name_col in df.columns else ""
        ci_emp = row.get(ci_emp_col, "") if ci_emp_col and ci_emp_col in df.columns else ""
        size_source, employees = evaluate_size_trust(
            ci_name, ci_emp, website_kind, platform_names
        )
        size_sources.append(size_source)

        matched_kw = _find_icp_keyword(type_val, subtypes_val, icp_keywords)
        category_matches.append(matched_kw)

        reviews_val = (
            _parse_number(row.get(reviews_col, ""))
            if reviews_col and reviews_col in df.columns
            else None
        )
        possible_solos.append(reviews_val is not None and reviews_val < min_reviews_solo)

        city_val = str(row.get(city_col, "") or "").strip().lower()
        state_val = str(row.get(state_col, "") or "").strip().lower()
        if city_val == priority_city:
            priorities.append(1)
        elif state_val == priority_state:
            priorities.append(2)
        else:
            priorities.append(3)

        # Skip ICP exclusion rules if already excluded (e.g. closed)
        pos = df.index.get_loc(idx)
        if exclude_reasons[pos]:
            continue

        # 1. Exclude domains
        if root_domain and root_domain in exclude_domains:
            exclude_reasons[pos] = "not_icp_hotel_or_gym"
            exclude_evidences[pos] = f"root_domain={root_domain}"
            continue

        # 2. Exclude main type only
        type_lower = type_val.lower()
        if type_lower and any(et in type_lower for et in exclude_types):
            exclude_reasons[pos] = "not_icp_category"
            exclude_evidences[pos] = f"type={type_val}"
            continue

        # 3. ICP keywords in type + subtypes
        if not matched_kw:
            exclude_reasons[pos] = "not_icp_category"
            exclude_evidences[pos] = f"no_icp_keyword (type={type_val})"
            continue

        # 4. Size > max_employees (trusted only)
        if size_source == "company_insights" and employees is not None and employees > max_employees:
            exclude_reasons[pos] = "size_over_50"
            exclude_evidences[pos] = f"ci_employees={int(employees)} ({ci_name})"

    df["size_source"] = size_sources
    df["category_match"] = category_matches
    df["possible_solo"] = possible_solos
    df["priority"] = priorities
    df["exclude_reason"] = exclude_reasons
    df["exclude_evidence"] = exclude_evidences
    return df
