from datetime import date, datetime, timedelta

from rotation import TZ, Person, Rotation, State, pickup_wednesday

PAIRS = [[Person("Wayne"), Person("Randall")], [Person("Zheng Feng"), Person("Sean")], [Person("Cameron"), Person("Dominic")]]


def at(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=TZ)


def test_duty_week_turns_over_at_thursday_9am():
    assert pickup_wednesday(at(2026, 12, 8, 20)) == date(2026, 12, 9)  # Tue 8pm
    assert pickup_wednesday(at(2026, 12, 9, 18)) == date(2026, 12, 9)  # Wed 6pm
    assert pickup_wednesday(at(2026, 12, 10, 8, 59)) == date(2026, 12, 9)  # Thu before handoff
    assert pickup_wednesday(at(2026, 12, 10, 9)) == date(2026, 12, 16)  # Thu handoff


def test_pairs_rotate_round_robin(tmp_path):
    wed = date(2026, 12, 16)
    r = Rotation(PAIRS, wed, State(str(tmp_path / "s.json")))
    assert [r.pair_index(wed + timedelta(weeks=k)) for k in range(4)] == [0, 1, 2, 0]


def test_done_survives_a_restart_and_old_swaps_are_dropped(tmp_path):
    path = tmp_path / "s.json"
    path.write_text('{"overrides": {"2026-12-23": 2}, "done": {"2026-12-09": "Wayne"}}')
    wed = date(2026, 12, 16)
    r = Rotation(PAIRS, wed, State(str(path)))
    assert r.pair_index(date(2026, 12, 23)) == 1
    r.mark_done(wed, "Randall")
    reloaded = Rotation(PAIRS, wed, State(str(path)))
    assert reloaded.done_by(wed) == "Randall"
    assert reloaded.done_by(date(2026, 12, 9)) == "Wayne"
    assert "overrides" not in path.read_text()
