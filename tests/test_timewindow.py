from http import HTTPStatus

import pytest
from aioresponses import aioresponses
from yarl import URL

from froeling import Froeling, endpoints
from froeling.datamodels.timewindow import (
    TimeWindowDay,
    TimeWindowPhase,
    TimeWindows,
    Weekday,
)
from froeling.exceptions import NetworkError

TOKEN = 'header.eyJ1c2VySWQiOjEyMzR9.signature'


def make_week() -> list[dict]:
    """API representation of a full week, one phase per day."""
    hours = [(6, 20), (6, 20), (6, 20), (6, 20), (6, 19), (7, 16), (9, 16)]
    return [
        {
            'id': 56 + i,
            'weekDay': wd.value,
            'phases': [{'startHour': sh, 'startMinute': 10, 'endHour': eh, 'endMinute': 0}],
        }
        for i, (wd, (sh, eh)) in enumerate(zip(Weekday, hours))
    ]


# --- Facility.update_time_windows ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_time_windows_posts_payload(load_json):
    facility_data = load_json('facility.json')
    url = endpoints.SET_FACILITY_TIME_WINDOWS.format(1234, 12345)

    with aioresponses() as m:
        m.get(endpoints.FACILITY.format(1234), status=200, payload=facility_data)
        m.post(url, status=200, payload={'updatedTimeWindowIds': [56]})

        async with Froeling(token=TOKEN) as api:
            f = await api.get_facility(12345)

            tw = TimeWindows._from_list(make_week())
            tw = tw.with_day(tw.monday.replace_phase(0, 5, 0, 21, 30))
            res = await f.update_time_windows(tw)

            assert res == {'updatedTimeWindowIds': [56]}

            calls = next(v for (method, u), v in m.requests.items() if method.upper() == 'POST' and u == URL(url))
            assert len(calls) == 1
            sent = calls[0].kwargs['json']
            assert sent == tw.to_list()
            assert sent[0] == {
                'id': 56,
                'weekDay': 'MONDAY',
                'phases': [{'startHour': 5, 'startMinute': 0, 'endHour': 21, 'endMinute': 30}],
            }


@pytest.mark.asyncio
async def test_update_time_windows_not_modified_returns_none(load_json):
    facility_data = load_json('facility.json')

    with aioresponses() as m:
        m.get(endpoints.FACILITY.format(1234), status=200, payload=facility_data)
        m.post(endpoints.SET_FACILITY_TIME_WINDOWS.format(1234, 12345), status=HTTPStatus.NOT_MODIFIED)

        async with Froeling(token=TOKEN) as api:
            f = await api.get_facility(12345)
            assert await f.update_time_windows(TimeWindows._from_list(make_week())) is None


@pytest.mark.asyncio
async def test_update_time_windows_error_raises(load_json):
    facility_data = load_json('facility.json')

    with aioresponses() as m:
        m.get(endpoints.FACILITY.format(1234), status=200, payload=facility_data)
        m.post(endpoints.SET_FACILITY_TIME_WINDOWS.format(1234, 12345), status=400, body='bad request')

        async with Froeling(token=TOKEN) as api:
            f = await api.get_facility(12345)
            with pytest.raises(NetworkError) as exc_info:
                await f.update_time_windows(TimeWindows._from_list(make_week()))
            assert exc_info.value.status == HTTPStatus.BAD_REQUEST


# --- Component parsing --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_component_update_parses_time_windows(load_json):
    component_data = load_json('component.json')
    component_data['timeWindowsView'] = make_week()

    with aioresponses() as m:
        m.get(endpoints.COMPONENT.format(1234, 12345, '1_100'), status=200, payload=component_data)

        async with Froeling(token=TOKEN) as api:
            c = api.get_component(12345, '1_100')
            await c.update()

            assert isinstance(c.time_windows, TimeWindows)
            assert c.time_windows.to_list() == make_week()
            assert c.time_windows.sunday.phases == (TimeWindowPhase(9, 10, 16, 0),)

            with pytest.deprecated_call():
                view = c.time_windows_view
            assert view == c.time_windows.values()


@pytest.mark.asyncio
async def test_component_time_windows_view_none_when_absent(load_json):
    component_data = load_json('component.json')
    component_data['timeWindowsView'] = []

    with aioresponses() as m:
        m.get(endpoints.COMPONENT.format(1234, 12345, '1_100'), status=200, payload=component_data)

        async with Froeling(token=TOKEN) as api:
            c = api.get_component(12345, '1_100')
            await c.update()
            assert c.time_windows is None
            with pytest.deprecated_call():
                assert c.time_windows_view is None


def test_generics_reexports_are_deprecated():
    from froeling.datamodels import generics

    with pytest.deprecated_call():
        assert generics.Weekday is Weekday
    with pytest.deprecated_call():
        assert generics.TimeWindowDay is TimeWindowDay
    with pytest.deprecated_call():
        assert generics.TimeWindowPhase is TimeWindowPhase
    with pytest.raises(AttributeError):
        generics.DoesNotExist  # noqa: B018


# --- TimeWindowPhase ----------------------------------------------------------------------------


def test_timewindow_phase_validation_and_to_dict():
    p = TimeWindowPhase.from_hm(6, 10, 24, 0)
    assert p.to_dict() == {'startHour': 6, 'startMinute': 10, 'endHour': 24, 'endMinute': 0}

    with pytest.raises(ValueError):
        TimeWindowPhase.from_hm(24, 0, 1, 0)

    with pytest.raises(ValueError):
        TimeWindowPhase.from_hm(10, 0, 9, 59)


@pytest.mark.parametrize(
    ('sh', 'sm', 'eh', 'em'),
    [
        (0, 0, 24, 0),  # whole day
        (0, 0, 0, 1),  # shortest possible phase
        (23, 59, 24, 0),
    ],
)
def test_timewindow_phase_valid_edge_cases(sh, sm, eh, em):
    TimeWindowPhase.from_hm(sh, sm, eh, em)


@pytest.mark.parametrize(
    ('sh', 'sm', 'eh', 'em', 'match'),
    [
        (-1, 0, 8, 0, 'hour'),
        (6, 0, 25, 0, 'hour'),
        (6, -1, 8, 0, 'minute'),
        (6, 0, 8, 60, 'minute'),
        (6, 0, 24, 30, 'hour == 24'),
        (8, 0, 8, 0, 'end time'),  # zero length, e.g. 00:00-00:00
        (0, 0, 0, 0, 'end time'),
        (9, 0, 8, 0, 'end time'),
    ],
)
def test_timewindow_phase_invalid_values(sh, sm, eh, em, match):
    with pytest.raises(ValueError, match=match):
        TimeWindowPhase.from_hm(sh, sm, eh, em)


def test_timewindow_phase_from_dict_rejects_non_int():
    with pytest.raises(TypeError):
        TimeWindowPhase._from_dict({'startHour': '6', 'startMinute': 0, 'endHour': 8, 'endMinute': 0})


def test_timewindow_phase_overlap():
    a = TimeWindowPhase.from_hm(6, 0, 8, 0)
    b = TimeWindowPhase.from_hm(7, 30, 9, 0)
    c = TimeWindowPhase.from_hm(8, 0, 10, 0)

    assert a._overlap(b) is True
    assert a._overlap(c) is False


# --- TimeWindowDay ------------------------------------------------------------------------------


def test_timewindow_day_modifications():
    day_dict = {
        'id': 1,
        'weekDay': 'MONDAY',
        'phases': [{'startHour': 6, 'startMinute': 0, 'endHour': 8, 'endMinute': 0}],
    }
    day = TimeWindowDay._from_dict(day_dict)

    with pytest.raises(ValueError):
        day.add_phase(7, 0, 9, 0)

    new_day = day.add_phase(9, 0, 10, 0)
    assert len(new_day.phases) == 2
    assert len(day.phases) == 1  # original untouched

    replaced = new_day.replace_phase(1, 10, 0, 11, 0)
    assert replaced.phases[1].start_hour == 10

    removed = replaced.remove_phase(1)
    assert len(removed.phases) == 1

    with pytest.raises(IndexError):
        removed.remove_phase(1)
    with pytest.raises(IndexError):
        removed.replace_phase(5, 10, 0, 11, 0)


def test_timewindow_day_replace_phase_overlap():
    day = TimeWindowDay(1, Weekday.MONDAY, ()).add_phase(6, 0, 8, 0).add_phase(10, 0, 12, 0)

    with pytest.raises(ValueError):
        day.replace_phase(1, 7, 0, 11, 0)

    # Replacing a phase may overlap the phase it replaces
    assert day.replace_phase(0, 7, 0, 9, 0).phases[0] == TimeWindowPhase(7, 0, 9, 0)


def test_timewindow_day_replace_phases():
    day = TimeWindowDay(1, Weekday.MONDAY, ())

    with pytest.raises(ValueError):
        day.replace_phases([TimeWindowPhase(6, 0, 8, 0), TimeWindowPhase(7, 0, 9, 0)])
    with pytest.raises(ValueError):
        day.replace_phases([TimeWindowPhase(8, 0, 6, 0)])

    new_day = day.replace_phases([TimeWindowPhase(6, 0, 8, 0), TimeWindowPhase(8, 0, 9, 0)])
    assert len(new_day.phases) == 2
    assert new_day.replace_phases([]).phases == ()


def test_timewindow_day_edit_resets_raw():
    day = TimeWindowDay._from_dict({'id': 1, 'weekDay': 'MONDAY', 'phases': []})
    assert day.raw != {}
    assert day.add_phase(6, 0, 8, 0).raw == {}


def test_timewindow_day_to_dict_roundtrip():
    day_dict = {
        'id': 1,
        'weekDay': 'FRIDAY',
        'phases': [{'startHour': 6, 'startMinute': 0, 'endHour': 8, 'endMinute': 0}],
    }
    assert TimeWindowDay._from_dict(day_dict).to_dict() == day_dict


# --- TimeWindows --------------------------------------------------------------------------------


def test_timewindow_wrapper_keys_and_props():
    tw = TimeWindows._from_list(make_week())
    assert len(tw) == 7
    assert tw.keys() == list(Weekday)
    assert Weekday.MONDAY in tw
    assert [d.weekday for d in tw] == list(Weekday)
    assert tw.items()[0] == (Weekday.MONDAY, tw.monday)
    assert tw.to_list() == make_week()

    for wd in Weekday:
        assert getattr(tw, wd.value.lower()).weekday == wd
        assert tw[wd] is tw.get(wd)


def test_timewindow_wrapper_missing_day():
    tw = TimeWindows(())
    assert Weekday.MONDAY not in tw
    with pytest.raises(KeyError):
        tw[Weekday.MONDAY]
    with pytest.raises(KeyError):
        tw.monday
    assert tw.get(Weekday.MONDAY) is None
    sentinel = object()
    assert tw.get(Weekday.MONDAY, sentinel) is sentinel


def test_timewindows_from_list_requires_full_week():
    with pytest.raises(ValueError):
        TimeWindows._from_list(make_week()[:6])

    duplicate_monday = make_week()
    duplicate_monday[6] = {**duplicate_monday[0], 'id': 99}
    with pytest.raises(ValueError):
        TimeWindows._from_list(duplicate_monday)


def test_timewindows_with_day():
    tw = TimeWindows._from_list(make_week())
    new_wednesday = tw.wednesday.add_phase(21, 0, 22, 0)

    new_tw = tw.with_day(new_wednesday)

    assert len(new_tw) == 7
    assert new_tw.keys() == tw.keys()  # order preserved
    assert new_tw.wednesday == new_wednesday
    assert tw.wednesday != new_wednesday  # original untouched
    for wd in Weekday:
        if wd != Weekday.WEDNESDAY:
            assert new_tw[wd] is tw[wd]

    with pytest.raises(KeyError):
        TimeWindows(()).with_day(new_wednesday)


def test_raw_is_ignored_for_equality_and_hashing():
    parsed = TimeWindowPhase._from_dict({'startHour': 6, 'startMinute': 0, 'endHour': 8, 'endMinute': 0})
    built = TimeWindowPhase.from_hm(6, 0, 8, 0)
    assert parsed == built
    assert hash(parsed) == hash(built)

    day = TimeWindowDay._from_dict({'id': 1, 'weekDay': 'MONDAY', 'phases': [parsed.to_dict()]})
    assert day == TimeWindowDay(1, Weekday.MONDAY, (built,))
    assert hash(day) == hash(TimeWindowDay(1, Weekday.MONDAY, (built,)))
