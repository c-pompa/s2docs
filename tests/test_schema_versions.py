"""Named schema snapshots: the registry resolves a build's VersionDate to `dl-2026-…-0.0.1`."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from s2docs.api.app import create_app
from s2docs.schema_versions import ERAS, SchemaEra, era_label, label_for, parse_version_date


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Dec 10 2026 12:16:28", date(2026, 12, 10)),
        ("Dec 06 2026", date(2026, 12, 6)),
        ("  Jan 01 2027 00:00:00 ", date(2027, 1, 1)),
        (None, None),
        ("", None),
        ("2026-12-10", None),  # ISO is not what steam.inf writes; refuse instead of guessing
        ("Dec 10", None),
        ("Xyz 10 2026", None),
        ("Feb 30 2026", None),
    ],
)
def test_parse_version_date(text, expected):
    assert parse_version_date(text) == expected


def test_deadlock_labels_switch_at_the_holiday_update():
    # The 2026 holiday update shipped as build 6905, VersionDate Dec 10 2026.
    assert label_for("deadlock", "Dec 09 2026 18:00:00") == "dl-2026-default-0.0.1"
    assert label_for("deadlock", "Dec 10 2026 12:16:28") == "dl-2026-christmasupdate-0.0.1"
    # An event keeps the year it started in, even when the build lands in January.
    assert label_for("deadlock", "Jan 05 2027 09:00:00") == "dl-2026-christmasupdate-0.0.1"
    # Valve's announced window is inclusive: Dec 10 2026 through Jan 12 2027; the next day reverts.
    assert label_for("deadlock", "Jan 12 2027 23:59:59") == "dl-2026-christmasupdate-0.0.1"
    assert label_for("deadlock", "Jan 13 2027 00:00:00") == "dl-2027-default-0.0.1"


def test_default_series_follows_the_build_year():
    assert label_for("cs2", "Oct 08 2026 14:54:05") == "cs2-2026-default-0.0.1"
    assert label_for("cs2", "Feb 01 2027 10:00:00") == "cs2-2027-default-0.0.1"


def test_undated_or_unknown_games_have_no_label():
    assert label_for("deadlock", None) is None
    assert label_for("deadlock", "not a date") is None
    assert label_for("tf2", "Dec 10 2026") is None


_MONTH_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def test_every_era_wears_its_own_label():
    for era in ERAS:
        date_text = f"{_MONTH_ABBR[era.starts.month - 1]} {era.starts.day} {era.starts.year}"
        assert era_label(era) == label_for(era.game, date_text)


def test_registry_entries_are_well_formed():
    for era in ERAS:
        assert era.game in {"cs2", "deadlock"}
        assert era.slug.isalnum() and era.slug == era.slug.lower()
        assert len(era.version.split(".")) == 3
    # Every event era needs a note saying which update it names, so the registry is self-explaining.
    assert all(era.note for era in ERAS if era.slug != "default")


def test_bad_era_is_rejected():
    with pytest.raises(ValueError):
        SchemaEra("deadlock", "christmas-update", date(2026, 12, 10), None, "0.0.1")  # hyphen in slug
    with pytest.raises(ValueError):
        SchemaEra("deadlock", "x", date(2026, 12, 10), None, "1.0")  # not major.minor.patch
    with pytest.raises(ValueError):
        SchemaEra("tf2", "x", date(2026, 12, 10), None, "0.0.1")  # no prefix
    with pytest.raises(ValueError):
        SchemaEra("deadlock", "x", date(2026, 12, 10), date(2026, 12, 1), "0.0.1")  # ends before starts


def test_api_exposes_the_label(db):
    with TestClient(create_app(db.path)) as c:
        games = c.get("/api/games").json()
        assert games[0]["id"] == "cs2"
        assert games[0]["schema_label"] == "cs2-2026-default-0.0.1"
        builds = c.get("/api/games/cs2/builds").json()
        assert builds[0]["schema_label"] == "cs2-2026-default-0.0.1"
