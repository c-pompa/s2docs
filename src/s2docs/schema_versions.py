"""Named schema snapshots: ``<game prefix>-<year>-<slug>-<major>.<minor>.<patch>``.

A build number says *when* a dump was taken, not *what schema line* it belongs to. Valve's large
content updates (the 2026 holiday update, the City Never Sleeps update) change a big share of what we
index, so every build also resolves to a human name::

    dl-2026-christmasupdate-0.0.1
    dl-2026-default-0.0.1
    cs2-2026-default-0.0.1

Rules (the procedure lives in ``docs/SCHEMA-VERSIONS.md``):

* This registry is the ONLY place an era is declared. Ingestion never writes it and the label is
  resolved from the build's ``VersionDate`` at read time, so editing the registry relabels every
  retained build without a re-ingest.
* ``default`` is the baseline between events. Its label takes the BUILD's year (a January 2027 build
  reads ``dl-2027-default-…``); an event keeps the year it started in (a January build of the 2026
  holiday event stays ``dl-2026-christmasupdate-…``).
* The trailing version is ``major.minor.patch``. Bump ``patch`` (``0.0.2``) when a build inside an
  era changes the schema meaningfully by adding a LATER era with the same slug; our own parser fixes
  never move it, because they do not change what Valve shipped.
* End of an event: set its ``ends`` date. Builds after it fall back to the default series. Compare
  the live build against the schema to decide whether Valve kept the event changes and, if they did,
  open the next default era at a bumped ``patch``.
* Valve announces event windows; we never guess one. An open-ended event era (``ends=None``) keeps
  naming builds until the announced end date is filled in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

# Deadlock convention from the owner: `dl-<year>-<event>-<version>`. CS2 has no seasonal schema line
# yet, so it only uses the default series.
GAME_PREFIX: dict[str, str] = {"deadlock": "dl", "cs2": "cs2"}

_SLUG_RE = re.compile(r"^[a-z0-9]+$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}


@dataclass(frozen=True, slots=True)
class SchemaEra:
    """One named window of game schema. ``starts``/``ends`` are inclusive ISO dates (UTC-agnostic)."""

    game: str
    slug: str
    starts: date
    ends: date | None  # None = open-ended until the announced event end is filled in
    version: str  # major.minor.patch, e.g. "0.0.1"
    note: str = ""

    def __post_init__(self) -> None:
        if self.game not in GAME_PREFIX:
            raise ValueError(f"unknown game {self.game!r}; add it to GAME_PREFIX")
        if not _SLUG_RE.match(self.slug):
            raise ValueError(f"slug {self.slug!r} must be lowercase alphanumerics only (hyphens are separators)")
        if not _VERSION_RE.match(self.version):
            raise ValueError(f"version {self.version!r} must be major.minor.patch")
        if self.ends is not None and self.ends < self.starts:
            raise ValueError(f"era {self.game}/{self.slug} ends before it starts")


_ERAS: tuple[SchemaEra, ...] = (
    # CS2 has no seasonal schema line; the default series covers every build.
    SchemaEra("cs2", "default", date(2026, 1, 1), None, "0.0.1", "baseline"),
    # Deadlock, 2026. Holiday update shipped 2026-12-10 (build 6905): Christmas broker, seasonal
    # snow, New Year fireworks. Valve announced the event window in the Steam news post: Dec 10 2026
    # through Jan 12 2027 inclusive (store.steampowered.com/news/app/1422450/view/708916870625886389).
    SchemaEra(
        "deadlock", "default", date(2026, 1, 1), date(2026, 12, 9), "0.0.1", "baseline before the holiday update"
    ),
    SchemaEra(
        "deadlock",
        "christmasupdate",
        date(2026, 12, 10),
        date(2027, 1, 12),
        "0.0.1",
        "2026 holiday update (build 6905): Christmas broker, seasonal snow, New Year fireworks; "
        "Valve window Dec 10 2026 - Jan 12 2027",
    ),
)

ERAS: tuple[SchemaEra, ...] = _ERAS


def parse_version_date(value: str | None) -> date | None:
    """Parse ``steam.inf``'s ``VersionDate`` (``"Dec 10 2026 12:16:28"`` or ``"Dec 10 2026"``).

    Month names are mapped explicitly instead of using ``strptime``'s ``%b``, which follows the
    process locale — the ingest runs on hosts with a non-English locale.
    """
    if not value:
        return None
    parts = value.strip().split()
    if len(parts) < 3:
        return None
    month = _MONTHS.get(parts[0][:3].lower())
    if month is None:
        return None
    try:
        day, year = int(parts[1]), int(parts[2])
        return date(year, month, day)
    except ValueError:
        return None


def eras_for(game: str) -> tuple[SchemaEra, ...]:
    """The registry entries for one game, in declaration (oldest-first) order."""
    return tuple(e for e in ERAS if e.game == game)


def _last_default_version(game: str) -> str:
    defaults = [e for e in eras_for(game) if e.slug == "default"]
    return max(defaults, key=lambda e: e.starts).version if defaults else "0.0.1"


def era_label(era: SchemaEra) -> str:
    """The label an era wears on its own start date (``default`` labels follow the build's year)."""
    return f"{GAME_PREFIX[era.game]}-{era.starts.year}-{era.slug}-{era.version}"


def label_for(game: str, version_date: str | None) -> str | None:
    """Resolve a build's schema label, e.g. ``dl-2026-christmasupdate-0.0.1``.

    Returns ``None`` only when the game has no prefix or the build date is unparseable; a dated build
    always gets a label (the default series when no event era covers it).
    """
    prefix = GAME_PREFIX.get(game)
    built = parse_version_date(version_date)
    if prefix is None or built is None:
        return None
    matches = [e for e in eras_for(game) if e.starts <= built and (e.ends is None or built <= e.ends)]
    if matches:
        # Later declaration wins: that is how a mid-event schema change gets its own bump.
        era = matches[-1]
        year = built.year if era.slug == "default" else era.starts.year
        return f"{prefix}-{year}-{era.slug}-{era.version}"
    # Outside every declared window: the default series continues, versioned by its latest entry.
    return f"{prefix}-{built.year}-default-{_last_default_version(game)}"
