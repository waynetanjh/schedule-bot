from datetime import date, datetime, timedelta

from rotation import TZ, Person, Rotation, State, pickup_wednesday

PAIRS = [[Person("Wayne"), Person("Randall")], [Person("Cameron"), Person("Dominic")], [Person("Zheng Feng"), Person("Sean")]]


def at(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=TZ)


def test_duty_week_turns_over_at_thursday_9am():
    assert pickup_wednesday(at(2026, 12, 8, 20)) == date(2026, 12, 9)  # Tue 8pm
    assert pickup_wednesday(at(2026, 12, 9, 18)) == date(2026, 12, 9)  # Wed 6pm
    assert pickup_wednesday(at(2026, 12, 10, 8, 59)) == date(2026, 12, 9)  # Thu before handoff
    assert pickup_wednesday(at(2026, 12, 10, 9)) == date(2026, 12, 16)  # Thu handoff


def test_pairs_rotate_and_swap(tmp_path):
    wed = date(2026, 12, 9)
    r = Rotation(PAIRS, wed, State(str(tmp_path / "s.json")))
    assert [r.pair_index(wed + timedelta(weeks=k)) for k in range(4)] == [0, 1, 2, 0]
    # Pair 1 (Wayne, Randall) trades this week with pair 3's next week, two weeks out.
    assert r.next_week_of(2, after=wed) == wed + timedelta(weeks=2)
    r.swap_weeks(wed, wed + timedelta(weeks=2))
    reloaded = Rotation(PAIRS, wed, State(str(tmp_path / "s.json")))
    assert [reloaded.pair_index(wed + timedelta(weeks=k)) for k in range(4)] == [2, 1, 0, 0]


def test_parse_weeks_accepts_common_date_formats():
    from rotation import parse_weeks
    today = date(2026, 12, 5)
    assert parse_weeks("12/16 12/23", today) == [date(2026, 12, 16), date(2026, 12, 23)]
    assert parse_weeks("Dec 16 dec 23", today) == [date(2026, 12, 16), date(2026, 12, 23)]
    assert parse_weeks("2026-12-14", today) == [date(2026, 12, 16)]  # a Monday counts as its duty week
    assert parse_weeks("1/6", today) == [date(2027, 1, 6)]  # no year: next January, not last
    assert parse_weeks("11/25", today) == [date(2026, 11, 25)]  # a recent past date stays in the past
