"""Tests the login process and USER endpoint."""

from unittest.mock import Mock

import pytest
from froeling import Froeling, endpoints, exceptions


@pytest.mark.asyncio
async def test_login_success(fake_api, load_json):
    login_data = load_json('login.json')
    token = 'header.eyJ1c2VySWQiOjEyMzR9.signature'

    fake_api.add(
        'POST',
        endpoints.LOGIN,
        status=200,
        json=login_data,
        headers={'Authorization': token},
    )

    async with Froeling(username='joe', password='pwd') as api:
        userdata = await api.get_userdata()  # should be cached. No new requests
        assert userdata.raw == login_data  # This includes the token.

        assert api.token == token
        assert api.user_id == 1234

        assert userdata.email == 'user@example.com'
        assert userdata.salutation == 'MR'
        assert userdata.firstname == 'James'
        assert userdata.surname == 'Doe'
        assert userdata.lang == 'de'
        assert userdata.role == 'USER'
        assert userdata.active is True
        assert (
            userdata.picture_url
            == 'https://connect-api.froeling.com/aks/connect/v1.0/resources/service/user/12345/picture'
        )
        assert userdata.facility_count is None

        assert userdata.address.street == 'Sesame street'
        assert userdata.address.zip == '12345'
        assert userdata.address.city == 'Somewhere'
        assert userdata.address.country == 'DE'


@pytest.mark.asyncio
async def test_login_failure_raises(fake_api, load_json):
    fake_api.add('POST', endpoints.LOGIN, status=401, json=load_json('login_bad_creds.json'))

    with pytest.raises(exceptions.AuthenticationError):
        async with Froeling(username='joe', password='pwd'):
            pass


@pytest.mark.asyncio
async def test_request_auto_reauth(fake_api, load_json):
    login_data = load_json('login.json')
    user_data = load_json('user.json')
    old_token = 'old.eyJ1c2VySWQiOjEyMzR9.signature'
    new_token = 'new.eyJ1c2VySWQiOjEyMzR9.signature'

    mock_token_callback = Mock()

    fake_api.add('GET', endpoints.USER.format(1234), status=401, body='security check failed')
    fake_api.add(
        'POST',
        endpoints.LOGIN,
        status=200,
        json=login_data,
        headers={'Authorization': new_token},
    )
    fake_api.add('GET', endpoints.USER.format(1234), status=200, json=user_data)

    async with Froeling(
        username='joe',
        password='pwd',
        token=old_token,
        auto_reauth=True,
        token_callback=mock_token_callback,
    ) as api:
        d = await api.get_userdata()
        assert d.raw == user_data

    mock_token_callback.assert_called_once_with(new_token)

    first, retry = fake_api.requests_to('GET', endpoints.USER.format(1234))
    assert first.headers['Authorization'] == old_token
    assert retry.headers['Authorization'] == new_token
    assert fake_api.requests_to('POST', endpoints.LOGIN)[0].json == {
        'osType': 'web',
        'username': 'joe',
        'password': 'pwd',
    }
