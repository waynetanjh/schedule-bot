from datetime import date, datetime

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
    r = Rotation(PAIRS, date(2026, 12, 9), State(str(tmp_path / "s.json")))
    assert [r.pair_index(date(2026, 12, 9) + (date(2026, 12, 16) - date(2026, 12, 9)) * k) for k in range(4)] == [0, 1, 2, 0]
    r.swap_with_next(date(2026, 12, 9))
    reloaded = Rotation(PAIRS, date(2026, 12, 9), State(str(tmp_path / "s.json")))
    assert reloaded.pair_index(date(2026, 12, 9)) == 1
    assert reloaded.pair_index(date(2026, 12, 16)) == 0
    assert reloaded.pair_index(date(2026, 12, 23)) == 2
