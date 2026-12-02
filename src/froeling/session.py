"""Manages authentication, requests and error handling."""

import base64
import json
import logging
from collections.abc import Callable
from http import HTTPStatus
from typing import Any

from aiohttp import ClientSession
from aiohttp.typedefs import StrOrURL

from froeling import endpoints, exceptions

HTTP_STATUS_SUCCESS_MIN = 200
HTTP_STATUS_SUCCESS_MAX = 299


class Session:
    """Represents an authenticated session with the API.

    A `Session` manages authentication, tokens, and connection details
    required to communicate with the backend. It can be created with
    either a username/password combination or an existing token.
    Both user_id and token are set if the user is logged in.

    Attributes:
        user_id (int | None): ID of the authenticated user.
        token (str | None): Active authentication token for this session.

    """

    user_id: int | None = None
    token: str | None = None

    def __init__(
        self,
        username: str | None = None,
        password: str | None = None,
        token: str | None = None,
        *,
        auto_reauth: bool = False,
        token_callback: Callable[[str], Any] | None = None,
        lang: str = 'en',
        logger: logging.Logger | None = None,
        clientsession: ClientSession | None = None,
    ) -> None:
        """Initialize a new Session.

        You can authenticate by providing a `username` and `password`,
        or by supplying an existing `token`. When `auto_reauth` is enabled,
        the session will attempt to automatically refresh expired tokens.

        Args:
        ----
            username (str | None): Username for authentication.
            password (str | None): Password for authentication.
            token (str | None): Existing authentication token.
            auto_reauth (bool): Whether to automatically refresh tokens
                when they expire. Defaults to False.
            token_callback (Callable[[str], Any] | None): Optional function
                that is called whenever a new token is obtained.
            lang (str): Preferred language for API responses. Defaults to `'en'`.
            logger (logging.Logger | None): Logger instance for debugging and events.
            clientsession (ClientSession | None): Optional aiohttp
                client session to reuse instead of creating a new one.
                A session passed in here is not closed by `close()`;
                closing it stays the caller's responsibility.

        """
        if not (token or (username and password)):
            msg = 'Set either token or username and password.'
            raise ValueError(msg)
        if auto_reauth and not (username and password):
            msg = 'Set username and password to use auto_reauth.'
            raise ValueError(msg)

        self.clientsession = clientsession or ClientSession()
        self._owns_clientsession = clientsession is None
        self._headers = {'Accept-Language': lang}
        self.username = username
        self.password = password
        self.auto_reauth = auto_reauth
        self.token_callback = token_callback

        if token:
            self.set_token(token)

        self._logger = logger or logging.getLogger(__name__)

    async def close(self) -> None:
        """Close the aiohttp client session, if this Session created it.

        A client session that was passed in via `clientsession` is left open.
        """
        if self._owns_clientsession:
            await self.clientsession.close()

    def set_token(self, token: str) -> None:
        """Set the token used in Authorization and updates/sets user-id.

        :param token The bearer token
        """
        self._headers['Authorization'] = token
        try:
            self.user_id = json.loads(base64.b64decode(token.split('.')[1] + '==').decode('utf-8'))['userId']
        except Exception as e:
            msg = 'Token is in an invalid format.'
            raise ValueError(msg) from e
        self.token = token

    async def login(self) -> dict:
        """Get a token using username and password.

        :return: Json sent by server (includes userdata)
        """
        data = {'osType': 'web', 'username': self.username, 'password': self.password}
        async with await self.clientsession.post(endpoints.LOGIN, json=data) as res:
            if not HTTP_STATUS_SUCCESS_MIN <= res.status <= HTTP_STATUS_SUCCESS_MAX:
                msg = f'Server returned {res.status}: "{await res.text()}"'
                raise exceptions.AuthenticationError(msg)
            token = res.headers['Authorization']
            if self.token_callback:
                self.token_callback(token)
            self.set_token(token)
            userdata = await res.json()
        self._logger.debug('Logged in with username and password.')
        return userdata

    async def request(
        self,
        method: str,
        url: StrOrURL,
        headers: dict | None = None,
        *,
        _retried: bool = False,
        **kwargs: Any,
    ) -> Any:
        """Do a web request and return the parsed JSON response.

        Args:
            method (str): HTTP method, e.g. `'get'`.
            url (StrOrURL): The URL to request.
            headers (dict | None): Additional headers for this request only.
            _retried (bool): Internal. True when this is the retry after renewing the token.
            **kwargs: Passed on to `aiohttp.ClientSession.request` (e.g. `json`).

        Raises:
            AuthenticationError: The request was unauthorized and could not be fixed by renewing the token.
            NetworkError: The server returned an unsuccessful status code.
            ParsingError: The response was not valid JSON.

        """
        self._logger.debug('Sent %s: %s', method.upper(), url)
        request_headers = self._headers | (headers or {})

        try:
            async with await self.clientsession.request(method, url, headers=request_headers, **kwargs) as res:
                if HTTP_STATUS_SUCCESS_MIN <= res.status <= HTTP_STATUS_SUCCESS_MAX:
                    r = await res.text()
                    self._logger.debug('Got %s', r)
                    return await res.json()

                # Read the error here; token renewal and the retry happen after the response is closed.
                status = res.status
                response_url = res.url
                error_data = await res.text()
        except json.decoder.JSONDecodeError as e:
            raise exceptions.ParsingError(e.msg, e.doc, e.pos, url) from e

        if status == HTTPStatus.UNAUTHORIZED:
            if not self.auto_reauth:
                self._logger.error('Request unauthorized')
                msg = 'Request not authorized: '
                raise exceptions.AuthenticationError(msg, error_data)
            if _retried:
                msg = 'Reauth did not work.'
                raise exceptions.AuthenticationError(msg, error_data)
            self._logger.info('Error %s, renewing token...', error_data)
            await self.login()
            self._logger.info('Reauthorized.')
            return await self.request(method, url, headers, _retried=True, **kwargs)

        msg = 'Unexpected return code'
        raise exceptions.NetworkError(msg, status=status, url=response_url, res=error_data)
