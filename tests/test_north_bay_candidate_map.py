import pandas as pd
import pytest

from on_mentalhealth.north_bay_candidate_map import service_domain_sets, repel_bubbles
import numpy as np


def test_site_membership_is_set_union_not_program_count():
    audit = pd.DataFrame({
        "program_id":["p1","p2","p3","p4","p5","p6"],
        "facility_id":["NB01","NB01","NB01","NB01","NB02","NB03"],
        "endpoint_class":["direct_or_intake","conditional_access","direct_or_intake",
                          "not_public_endpoint","conditional_access","not_public_endpoint"]})
    mapping = pd.DataFrame({
        "program_id":audit.program_id,
        "domain_membership":["A","M|A","M","H","","H"],
        "rationale":["source"]*6})
    program, sites = service_domain_sets(audit,mapping)
    a = sites.set_index("facility_id")
    assert a.loc["NB01","domain_set"] == "A|M"
    assert a.loc["NB01","domain_count"] == 2
    assert a.loc["NB01","candidate_program_entries"] == 3
    assert not a.loc["NB01","has_H"]
    assert a.loc["NB02","membership_status"] == "undetermined"
    assert a.loc["NB02","domain_count"] == 0
    assert "NB03" not in a.index
    assert len(program) == 6


def test_domain_mapping_rejects_invalid_or_missing_programs():
    audit=pd.DataFrame({"program_id":["p1"],"facility_id":["NB01"],
                        "endpoint_class":["direct_or_intake"]})
    mapping=pd.DataFrame({"program_id":["p1"],"domain_membership":["A|Q"],
                          "rationale":["source"]})
    with pytest.raises(ValueError,match="Invalid domain"):
        service_domain_sets(audit,mapping)
    with pytest.raises(ValueError,match="reconcile"):
        service_domain_sets(audit,mapping.iloc[0:0])


def test_plot_collision_offsets_preserve_source_coordinates():
    original=np.array([[30.,30.],[30.,30.],[32.,30.]])
    saved=original.copy()
    plotted=repel_bubbles(original,16,np.array([0,0,100,100]))
    assert np.array_equal(original,saved)
    assert all(np.linalg.norm(plotted[i]-plotted[j])>=15.9
               for i in range(len(plotted)) for j in range(i))
