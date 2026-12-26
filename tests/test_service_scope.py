import pandas as pd

from on_mentalhealth.service_scope import CORE_TOTAL, classify_directory, core_inventory
from on_mentalhealth.plots import largest_communities


def test_scope_excludes_unrelated_neighbors_and_preserves_review():
    records = pd.DataFrame({
        "csduid": ["a"] * 7,
        "SERV_TYPE": ["Mental Health and Addiction Organization"] * 3 +
                     ["Children's Treatment Centre", "Hospital", "HIV AIDS and Hep C Program", "Pharmacy"],
        "SERV_DET": ["Mental Health Services", "Addiction Services",
                     "Addiction Services And Mental Health Services", None, "Site", "HR Program", "Retail Pharmacy"],
        "EN_NAME": ["Counselling Centre", "Treatment Centre", "Integrated Centre", "Daycare",
                    "Mental Health Centre", "HIV service", "Methadone dispensing pharmacy"],
        "EN_ALT": [None] * 7,
    })
    result = classify_directory(records)
    assert result.core_scope_status.tolist() == ["included"] * 3 + ["excluded", "review", "review", "excluded"]
    regions = pd.DataFrame({"csduid": ["a", "b", "c"], "csd_name": ["A", "B", "C"],
                            "cd_name": ["D"]*3, "scope_class": ["northern"]*3,
                            "population_2021": [100, 200, None], "geometry_available": [True, True, False]})
    gold = core_inventory(regions, result.loc[result.core_scope_status.eq("included")])
    assert gold[CORE_TOTAL].iloc[0] == 3
    assert gold.locations_combined_mha.iloc[0] == 1
    assert gold[CORE_TOTAL].iloc[1] == 0
    assert pd.isna(gold[CORE_TOTAL].iloc[2])


def test_city_ranking_is_by_population_not_record_count():
    records = pd.DataFrame({"csduid": ["b", "a", "c"], "population_2021": [100, 200, None], CORE_TOTAL: [15, 1, 60]})
    assert largest_communities(records, 2).csduid.tolist() == ["a", "b"]
