"""Whose turn it is to take the trash out, worked out from the date.

A duty week is named by its pickup Wednesday. It starts when the previous pair hands off on
Thursday at 9am and ends at the next Thursday 9am. Pairs take turns in roster order, counted
from the anchor Wednesday.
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
    """Who tapped Done each week, kept in one JSON file so a restart keeps them."""

    def __init__(self, path: str):
        self.path = path
        self.done: dict[str, str] = {}
        if os.path.exists(path):
            with open(path) as f:
                self.done = json.load(f).get("done", {})

    def save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"done": self.done}, f, indent=2)
        os.replace(tmp, self.path)


class Rotation:
    def __init__(self, roster: list[list[Person]], anchor: date, state: State):
        self.roster = roster
        self.anchor = anchor
        self.state = state

    def pair_index(self, week: date) -> int:
        return ((week - self.anchor).days // 7) % len(self.roster)

    def pair(self, week: date) -> list[Person]:
        return self.roster[self.pair_index(week)]

    def done_by(self, week: date) -> str | None:
        return self.state.done.get(week.isoformat())

    def mark_done(self, week: date, name: str) -> None:
        self.state.done[week.isoformat()] = name
        self.state.save()
