"""Test the FACILITY endpoint."""

import pytest
from http import HTTPStatus
from froeling import Froeling, endpoints


@pytest.mark.asyncio
async def test_facility_get_components(fake_api, load_json):
    facility_data = load_json('facility.json')
    component_list_data = load_json('component_list.json')

    token = 'header.eyJ1c2VySWQiOjEyMzR9.signature'

    fake_api.add('GET', endpoints.FACILITY.format(1234), status=200, json=facility_data)
    fake_api.add(
        'GET',
        endpoints.COMPONENT_LIST.format(1234, 12345),
        status=200,
        json=component_list_data,
    )

    async with Froeling(token=token) as api:
        f = await api.get_facility(12345)
        components = await f.get_components()
        assert len(components) == 5
        c = components[0]
        assert c.raw == component_list_data[0]

        assert c.component_id == '1_100'
        assert c.display_name == 'some display name'
        assert c.display_category == 'Kessel'
        assert c.standard_name == 'Kessel'
        assert c.type == 'BOILER'
        assert c.sub_type == 'WOODCHIP'


@pytest.mark.asyncio
async def test_component_update(fake_api, load_json):
    component_data = load_json('component.json')

    token = 'header.eyJ1c2VySWQiOjEyMzR9.signature'

    fake_api.add(
        'GET',
        endpoints.COMPONENT.format(1234, 12345, '1_100'),
        status=200,
        json=component_data,
    )

    async with Froeling(token=token) as api:
        c = api.get_component(12345, '1_100')
        assert c.raw == {}
        await c.update()
        assert c.raw == component_data
        for p in c.parameters.values():
            p.display_value
        # TODO: Add asserts


@pytest.mark.asyncio
async def test_component_set_value(fake_api, load_json):
    component_data = load_json('component.json')

    token = 'header.eyJ1c2VySWQiOjEyMzR9.signature'

    fake_api.add(
        'GET',
        endpoints.COMPONENT.format(1234, 12345, '1_100'),
        status=200,
        json=component_data,
    )
    fake_api.add(
        'PUT',
        endpoints.SET_PARAMETER.format(1234, 12345, '3_0'),
        status=HTTPStatus.NOT_MODIFIED,
        json='successmessage',
    )
    fake_api.add(
        'PUT',
        endpoints.SET_PARAMETER.format(1234, 12345, '3_0'),
        status=200,
        json='successmessage',
    )

    async with Froeling(token=token) as api:
        c = api.get_component(12345, '1_100')
        await c.update()
        msg = await list(c.parameters.values())[0].set_value('testvalue')
        assert msg is None

        msg = await list(c.parameters.values())[0].set_value('testvalue')
        assert msg == 'successmessage'
