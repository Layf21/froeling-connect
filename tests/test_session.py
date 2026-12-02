"""Tests for Session: client session ownership, per-request headers and token renewal."""

import aiohttp
import pytest

from froeling import Froeling, endpoints, exceptions

TOKEN = 'header.eyJ1c2VySWQiOjEyMzR9.signature'
OLD_TOKEN = 'old.eyJ1c2VySWQiOjEyMzR9.signature'
NEW_TOKEN = 'new.eyJ1c2VySWQiOjEyMzR9.signature'


# --- Client session ownership ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_owned_clientsession_is_closed(fake_api):
    async with Froeling(token=TOKEN) as api:
        clientsession = api.session.clientsession
        assert not clientsession.closed
    assert clientsession.closed


@pytest.mark.asyncio
async def test_external_clientsession_is_not_closed(fake_api, load_json):
    fake_api.add('GET', endpoints.FACILITY.format(1234), json=load_json('facility.json'))

    async with aiohttp.ClientSession() as clientsession:
        async with Froeling(token=TOKEN, clientsession=clientsession) as api:
            await api.get_facilities()
        assert not clientsession.closed

        # The client can be closed explicitly too, and the session stays usable afterwards.
        await Froeling(token=TOKEN, clientsession=clientsession).close()
        assert not clientsession.closed


@pytest.mark.asyncio
async def test_external_clientsession_is_not_closed_on_failed_login(fake_api, load_json):
    fake_api.add('POST', endpoints.LOGIN, status=401, json=load_json('login_bad_creds.json'))

    async with aiohttp.ClientSession() as clientsession:
        with pytest.raises(exceptions.AuthenticationError):
            async with Froeling(username='joe', password='pwd', clientsession=clientsession):
                pass
        assert not clientsession.closed


# --- Per-request headers -----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_request_headers_do_not_leak_into_session(fake_api, load_json):
    url = endpoints.USER.format(1234)
    fake_api.add('GET', url, json=load_json('user.json'))
    fake_api.add('GET', url, json=load_json('user.json'))

    async with Froeling(token=TOKEN) as api:
        await api.session.request('get', url, headers={'X-Test': '1'})
        await api.session.request('get', url)

    first, second = fake_api.requests_to('GET', url)
    assert first.headers['X-Test'] == '1'
    assert 'X-Test' not in second.headers
    assert second.headers['Authorization'] == TOKEN


# --- Token renewal -----------------------------------------------------------------------------


def queue_login(fake_api, load_json, token: str = NEW_TOKEN) -> None:
    fake_api.add('POST', endpoints.LOGIN, json=load_json('login.json'), headers={'Authorization': token})


def reauth_client(**kwargs) -> Froeling:
    return Froeling(username='joe', password='pwd', token=OLD_TOKEN, auto_reauth=True, **kwargs)


@pytest.mark.asyncio
async def test_retry_after_reauth_keeps_request_headers(fake_api, load_json):
    url = endpoints.USER.format(1234)
    fake_api.add('GET', url, status=401, body='security check failed')
    queue_login(fake_api, load_json)
    fake_api.add('GET', url, json=load_json('user.json'))

    async with reauth_client() as api:
        await api.session.request('get', url, headers={'X-Test': '1'})

    first, retry = fake_api.requests_to('GET', url)
    assert first.headers['X-Test'] == '1'
    assert retry.headers['X-Test'] == '1'
    assert retry.headers['Authorization'] == NEW_TOKEN


@pytest.mark.asyncio
async def test_failed_retry_does_not_disable_later_reauth(fake_api, load_json):
    url = endpoints.USER.format(1234)
    # First call: token expired, login works, but the retried request fails with a server error.
    fake_api.add('GET', url, status=401, body='security check failed')
    queue_login(fake_api, load_json)
    fake_api.add('GET', url, status=500, body='server error')
    # Later call: token expired again. This must trigger a new login, not 'Reauth did not work'.
    fake_api.add('GET', url, status=401, body='security check failed')
    queue_login(fake_api, load_json)
    fake_api.add('GET', url, json=load_json('user.json'))

    async with reauth_client() as api:
        with pytest.raises(exceptions.NetworkError):
            await api.session.request('get', url)
        assert await api.session.request('get', url) == load_json('user.json')

    assert len(fake_api.requests_to('POST', endpoints.LOGIN)) == 2


@pytest.mark.asyncio
async def test_reauth_gives_up_after_one_retry(fake_api, load_json):
    url = endpoints.USER.format(1234)
    fake_api.add('GET', url, status=401, body='security check failed')
    queue_login(fake_api, load_json)
    fake_api.add('GET', url, status=401, body='still unauthorized')

    async with reauth_client() as api:
        with pytest.raises(exceptions.AuthenticationError, match='Reauth did not work'):
            await api.session.request('get', url)

    assert len(fake_api.requests_to('POST', endpoints.LOGIN)) == 1


@pytest.mark.asyncio
async def test_unauthorized_without_auto_reauth_raises(fake_api):
    url = endpoints.USER.format(1234)
    fake_api.add('GET', url, status=401, body='security check failed')

    async with Froeling(token=TOKEN) as api:
        with pytest.raises(exceptions.AuthenticationError, match='not authorized'):
            await api.session.request('get', url)

    assert fake_api.requests_to('POST', endpoints.LOGIN) == []

