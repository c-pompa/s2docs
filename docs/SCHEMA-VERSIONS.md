# Named schema snapshots (`dl-2026-christmasupdate-0.0.1`)

A build number says *when* a dump was taken. It does not say *which schema line* the dump belongs to:
Valve's big content drops (the 2026 holiday update, a "City Never Sleeps" update) change a large share
of everything we index — convars, entities, schema classes, Pulse — and the builds on either side of
one are not comparable by number alone.

So every indexed build also resolves to a **schema label**:

```
<game prefix>-<year>-<slug>-<major>.<minor>.<patch>
```

| example | meaning |
| --- | --- |
| `dl-2026-christmasupdate-0.0.1` | Deadlock, 2026 holiday update |
| `dl-2026-default-0.0.1` | Deadlock baseline before the next event |
| `cs2-2026-default-0.0.1` | CS2 baseline (CS2 has no seasonal schema line yet) |

The label is exposed by `GET /api/games`, `GET /api/stats`, `GET /api/games/<game>/builds`, the MCP
`list_games` tool, the web UI (nav build line, Index stats, home, Build diff) and
`s2docs schema-versions`.

## Where it lives

`src/s2docs/schema_versions.py` holds the registry (`ERAS`). It is the **only** place an era is
declared. The label is resolved from the build's `steam.inf` `VersionDate` at read time (not written
by ingestion), so editing the registry relabels every retained build without re-ingesting and without
a migration.

`PRAGMA user_version` / `Stats.schema_version` is a different thing — the version of *our SQLite
schema*, bumped by migrations under `src/s2docs/db/migrations/`. Never conflate the two.

## Start of a large update (Valve announces the event)

1. Take Valve's announced window. Do not guess an end date; an open-ended era (`ends=None`) is
   honest until they publish one.
2. Append one `SchemaEra` to `ERAS`, with `starts` = the event's first day, `version="0.0.1"`, and a
   `note` naming the update and the first build that carries it.
3. Verify the label resolves for the build that shipped the update:

   ```bash
   uv run s2docs schema-versions
   curl -s localhost:8812/api/games | python3 -m json.tool
   ```

4. The normal `s2docs sync` stays the only ingest path; nothing else changes.

Slugs are lowercase alphanumerics only (`christmasupdate`, `cityneversleeps`) — hyphens separate the
parts of the label. The year is the year the event started, so a January build of the 2026 holiday
event still reads `dl-2026-christmasupdate-…`.

## A schema change inside an event

Valve often ships several builds during one event. Append a **later** `SchemaEra` with the same
`slug`, the date the schema changed, and the bumped version:

```python
SchemaEra("deadlock", "christmasupdate", date(2026, 12, 20), None, "0.0.2", "…what changed…")
```

Resolution picks the latest matching entry, so every build from that date wears `0.0.2` while older
builds keep `0.0.1`. Bump for **Valve's** schema changes; our own parser fixes never move the version,
because they do not change what the game ships.

## Where the window comes from

Valve announces event windows in the Steam news post for the app (`store.steampowered.com/news/app/<appid>`).
The text is **prose inside the post**, not a structured field: the public
`ISteamNews/GetNewsForApp/v2` endpoint (no key needed) returns the post in `appnews.newsitems[].contents`, and
a window reads like "will run from Thursday December 10th, 2026 to Tuesday January 12th, 2027." The store
events JSON endpoint (`/events/ajaxgeteventsforapp`) redirects to the news hub and exposes no start/end
timestamps, so there is nothing machine-readable to ingest — read the sentence, record it in `ERAS`, and keep
the registry as the audited source. One-off check:

```bash
curl -s "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=1422450&count=5&maxlength=0" \
  | python3 -c "import json,sys; [print(i['title'], '|', i['contents'][:400]) for i in json.load(sys.stdin)['appnews']['newsitems']]"
```

The 2026 holiday window (Dec 10 2026 – Jan 12 2027 inclusive) is recorded on the `christmasupdate` era;
builds from 2027-01-13 fall back to `dl-2027-default-0.0.1` unless a default era with a bumped version is
added first.

## End of an event (revert to the default series)

1. Set the event era's `ends` to the announced last day (inclusive). Builds after it fall back to the
   default series automatically (`dl-<build year>-default-<version>`).
2. Compare the live build against the previous default schema — `GET /api/games/deadlock/diff` between
   the last pre-event build and the current one. If Valve **kept** the event changes, open the next
   default era at the next `patch` (`dl-2026-default-0.0.2`) and note that the hook survived; if they
   reverted the game, continue the previous default version unchanged.
3. A new calendar year that begins outside any event starts `dl-<year>-default-…` on its own (default
   labels take the build's year), so only the version needs a decision.
