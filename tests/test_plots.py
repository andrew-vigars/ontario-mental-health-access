import pandas as pd

from on_mentalhealth.plots import MHA, coverage_summary


def test_coverage_summary_preserves_unknown_counts_and_population():
    table = pd.DataFrame({"population_2021": [100, 200, 300, None, 0],
                          MHA: [0, 2, None, 0, 1]})
    result = coverage_summary(table)
    assert result["csds"] == 5
    assert result["no_record_csds"] == 2
    assert result["record_csds"] == 2
    assert result["unknown_record_csds"] == 1
    assert result["known_population"] == 600
    assert result["no_record_known_population"] == 100
    assert result["record_known_population"] == 200
    assert result["unknown_record_known_population"] == 300
    assert result["missing_population_csds"] == 1
    assert result["mha_records"] == 3
