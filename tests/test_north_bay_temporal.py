import pandas as pd
import pytest

from on_mentalhealth.north_bay_temporal import hourly_schedule, count_hours, minute


def inputs(kind="program_hours"):
    programs = pd.DataFrame([dict(program_id="P1", facility_id="S1", program="Test",
                                  primary_subtype="test", endpoint_class="direct_or_intake"),
                             dict(program_id="P2", facility_id="S2", program="Other",
                                  primary_subtype="test", endpoint_class="conditional_access")])
    evidence = pd.DataFrame([dict(program_id="P1", days="Mon", start="08:30", end="16:20",
                                  schedule_kind=kind, evidence_date="2026-12-26",
                                  source_url="https://example.org", notes="")])
    return programs, evidence


def test_partial_minutes_and_unknown():
    programs, evidence = inputs()
    hourly = hourly_schedule(programs, evidence)
    assert len(hourly) == 336
    a = hourly.loc[hourly.program_id.eq("P1")].set_index("week_hour")
    assert a.loc[8, "access_window_minutes"] == 30
    assert a.loc[9, "access_window_minutes"] == 60
    assert a.loc[16, "access_window_minutes"] == 20
    assert a.loc[32, "access_window_minutes"] == 0
    assert hourly.loc[hourly.program_id.eq("P2"), "access_window_minutes"].isna().all()
    c = count_hours(hourly).set_index("week_hour")
    assert c.loc[8, "partial_hour_programs"] == 1
    assert c.loc[8, "unknown_programs"] == 1
    assert (c.scheduled_open_programs + c.closed_programs + c.unknown_programs == c.candidate_programs).all()


@pytest.mark.parametrize("kind", ["staffing_not_intake_hours", "agency_office_hours", "clinic_office_hours"])
def test_proxy_hours_are_not_access(kind):
    programs, evidence = inputs(kind)
    hourly = hourly_schedule(programs, evidence)
    assert hourly.access_window_minutes.isna().all()
    assert hourly.loc[hourly.program_id.eq("P1") & hourly.week_hour.eq(8), "scheduled_minutes"].iloc[0] == 30


def test_validation_of_time_and_overlap():
    assert minute("24:00") == 1440
    with pytest.raises(ValueError):
        minute("24:10")
    programs, evidence = inputs()
    with pytest.raises(ValueError, match="Overlapping"):
        hourly_schedule(programs, pd.concat([evidence, evidence]))
