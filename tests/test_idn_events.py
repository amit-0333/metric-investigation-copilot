import pandas as pd
import yaml


def load_events():
    return yaml.safe_load(open("config.yaml"))["known_events_idn"]


def test_idn_event_count():
    assert len(load_events()) == 44


def test_idn_events_have_valid_dates():
    for event in load_events():
        start = pd.to_datetime(event["start"])
        end = pd.to_datetime(event["end"])
        assert start <= end
        assert start >= pd.to_datetime("2023-01-01")
        assert end <= pd.to_datetime("2026-01-01")