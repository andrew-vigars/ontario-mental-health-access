"""Conservative, auditable scope for direct MHA and homelessness services.

MOHSERLO organization classifications are evidence of broad service domains,
not verified programs. Other source types remain outside the core inventory
unless separate program-level evidence is acquired and validated.
"""
from __future__ import annotations

import pandas as pd

SCOPE_ID = "core_mha_homelessness_v1"
MHA_SOURCE = "Mental Health and Addiction Organization"
CORE_TOTAL = "core_directory_records"
CLASS_LABELS = {
    "mental_health": "Mental health services",
    "addiction": "Addiction services",
    "combined_mha": "Mental health and addiction services",
    "unspecified_mha": "MHA service detail unspecified",
}
CLASS_COLUMNS = {key: f"locations_{key}" for key in CLASS_LABELS}
DETAIL_CLASSES = {
    "mental health services": "mental_health",
    "addiction services": "addiction",
    "addiction services and mental health services": "combined_mha",
}


def classify_directory(sites):
    """Keep every source record for audit; only explicit MHA classifications enter gold."""
    result = sites.copy()
    included = result.SERV_TYPE.eq(MHA_SOURCE)
    details = result.SERV_DET.fillna("").str.strip().str.casefold()
    result["core_service_class"] = pd.Series(None, index=result.index, dtype="object")
    result.loc[included, "core_service_class"] = details[included].map(DETAIL_CLASSES).fillna("unspecified_mha")
    result["core_scope_status"] = "excluded"
    result["core_scope_reason"] = "No explicit eligible service classification in source"
    # Relevant-looking hospital/community provider records and HR Program codes
    # are audit candidates, not additional counts. They may duplicate MHA rows.
    names = result.EN_NAME.fillna("").astype(str) + " " + result.EN_ALT.fillna("").astype(str)
    named_review = result.SERV_TYPE.isin(["Hospital", "Community Support Service"]) & names.str.contains(
        r"mental health|addiction|psychiatr|homeless|withdrawal|detox|crisis|harm reduction|supportive housing",
        case=False, regex=True)
    hr_review = result.SERV_TYPE.eq("HIV AIDS and Hep C Program") & result.SERV_DET.fillna("").str.contains(
        r"\bHR Program\b", case=False, regex=True)
    result.loc[named_review | hr_review, "core_scope_status"] = "review"
    result.loc[named_review, "core_scope_reason"] = "Relevant provider name; verify specific program and deduplicate"
    result.loc[hr_review, "core_scope_reason"] = "HR Program source code; confirm harm reduction definition and delivery"
    result.loc[included, "core_scope_status"] = "included"
    result.loc[included, "core_scope_reason"] = "Explicit MOHSERLO mental health and addiction organization classification"
    return result


def core_inventory(regions, core_sites):
    """Mutually exclusive source detail counts; combined rows counted once."""
    if not core_sites.core_service_class.isin(CLASS_LABELS).all():
        raise ValueError("Unknown or excluded class in core service inventory")
    columns = list(CLASS_COLUMNS.values())
    counts = (core_sites.groupby(["csduid", "core_service_class"]).size().unstack(fill_value=0)
              .reindex(columns=CLASS_LABELS, fill_value=0).rename(columns=CLASS_COLUMNS))
    table = regions[["csduid", "csd_name", "cd_name", "scope_class", "population_2021", "geometry_available"]].merge(
        counts, on="csduid", how="left", validate="one_to_one")
    for col in columns:
        table[col] = table[col].fillna(0).where(table.geometry_available).astype("Int64")
    table[CORE_TOTAL] = table[columns].sum(axis=1, min_count=len(columns)).astype("Int64")
    return table
