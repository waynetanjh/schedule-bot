"""Whose turn it is to take the trash out, worked out from the date.

A duty week is named by its pickup Wednesday. It starts when the previous pair hands off on
Thursday at 9am and ends at the next Thursday 9am. Pairs take turns in roster order, counted
from the anchor Wednesday, unless a /swap stored an override for that week.
"""

import json
import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Los_Angeles")
HANDOFF = time(9, 0)
WEDNESDAY = 2
THURSDAY = 3


@dataclass(frozen=True)
class Person:
    name: str
    id: int | None = None


def load_roster(raw: str) -> list[list[Person]]:
    """ROSTER is JSON: a list of pairs, each a list of {"name": ..., "id": ...}."""
    return [[Person(p["name"], p.get("id")) for p in pair] for pair in json.loads(raw)]


def pickup_wednesday(now: datetime) -> date:
    """The pickup Wednesday of the duty week that `now` falls in."""
    now = now.astimezone(TZ)
    if now.weekday() == THURSDAY and now.time() < HANDOFF:
        return now.date() - timedelta(days=1)
    return now.date() + timedelta(days=(WEDNESDAY - now.weekday()) % 7)


class State:
    """Swaps and who tapped Done, kept in one JSON file so a restart keeps them."""

    def __init__(self, path: str):
        self.path = path
        self.data = {"overrides": {}, "done": {}}
        if os.path.exists(path):
            with open(path) as f:
                self.data.update(json.load(f))

    def save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f, indent=2)
        os.replace(tmp, self.path)


class Rotation:
    def __init__(self, roster: list[list[Person]], anchor: date, state: State):
        self.roster = roster
        self.anchor = anchor
        self.state = state

    def pair_index(self, week: date) -> int:
        override = self.state.data["overrides"].get(week.isoformat())
        if override is not None:
            return override
        return ((week - self.anchor).days // 7) % len(self.roster)

    def pair(self, week: date) -> list[Person]:
        return self.roster[self.pair_index(week)]

    def next_week_of(self, i: int, after: date) -> date | None:
        """The first duty week after `after` that pair `i` is on."""
        for k in range(1, 2 * len(self.roster) + 1):
            week = after + timedelta(days=7 * k)
            if self.pair_index(week) == i:
                return week
        return None

    def swap_weeks(self, a: date, b: date) -> None:
        ia, ib = self.pair_index(a), self.pair_index(b)
        self.state.data["overrides"][a.isoformat()] = ib
        self.state.data["overrides"][b.isoformat()] = ia
        self.state.save()

    def done_by(self, week: date) -> str | None:
        return self.state.data["done"].get(week.isoformat())

    def mark_done(self, week: date, name: str) -> None:
        self.state.data["done"][week.isoformat()] = name
        self.state.save()
