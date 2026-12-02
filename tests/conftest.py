import json
from collections import defaultdict, deque
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from aiohttp import web
from aiohttp.test_utils import TestServer
from yarl import URL

from froeling import endpoints

REAL_API_ORIGIN = 'https://connect-api.froeling.com'
UNEXPECTED_REQUEST_STATUS = 599


@pytest.fixture
def load_json():
    """Load captured JSON responses from tests/responses/."""

    def _loader(name: str):
        path = Path(__file__).parent / 'responses' / name
        with open(path, encoding='utf-8') as f:
            return json.load(f)

    return _loader


@dataclass
class RecordedRequest:
    method: str
    path: str
    headers: dict[str, str]
    json: Any


@dataclass
class _Response:
    status: int
    json: Any
    body: str | None
    headers: dict[str, str]


@dataclass
class FakeAPI:
    """A local stand-in for the Fröling API.

    Queue responses with `add`; each queued response answers exactly one request.
    Every request that reaches the server is recorded in `requests`. At teardown the test
    fails if a request had no queued response (`unexpected`) or a queued response was never
    requested (`unused`).
    """

    requests: list[RecordedRequest] = field(default_factory=list)
    unexpected: list[RecordedRequest] = field(default_factory=list)
    _responses: dict[tuple[str, str], deque[_Response]] = field(default_factory=lambda: defaultdict(deque))

    def add(
        self,
        method: str,
        url: str,
        *,
        status: int = HTTPStatus.OK,
        json: Any = None,
        body: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Queue a response for `method` on `url` (a full URL or just a path)."""
        self._responses[(method.upper(), URL(url).path)].append(_Response(status, json, body, headers or {}))

    def requests_to(self, method: str, url: str) -> list[RecordedRequest]:
        """Return the recorded requests for `method` on `url` (a full URL or just a path)."""
        path = URL(url).path
        return [r for r in self.requests if r.method == method.upper() and r.path == path]

    def unused(self) -> list[tuple[str, str]]:
        """Return (method, path) for every queued response that was never requested."""
        return [key for key, queue in self._responses.items() for _ in queue]

    async def _handle(self, request: web.Request) -> web.Response:
        raw = await request.read()
        recorded = RecordedRequest(
            method=request.method,
            path=request.path,
            headers=dict(request.headers),
            json=json.loads(raw) if raw and request.content_type == 'application/json' else None,
        )
        self.requests.append(recorded)

        queue = self._responses.get((request.method, request.path))
        if not queue:
            self.unexpected.append(recorded)
            return web.Response(status=UNEXPECTED_REQUEST_STATUS, text=f'No response queued for {request.method} {request.path}')

        res = queue.popleft()
        if res.status == HTTPStatus.NOT_MODIFIED:
            return web.Response(status=res.status, headers=res.headers)
        if res.body is not None:
            return web.Response(status=res.status, text=res.body, headers=res.headers)
        return web.json_response(res.json, status=res.status, headers=res.headers)


@pytest_asyncio.fixture
async def fake_api(monkeypatch):
    """Run a FakeAPI server and point every endpoint in `froeling.endpoints` at it."""
    api = FakeAPI()
    app = web.Application()
    app.router.add_route('*', '/{tail:.*}', api._handle)

    async with TestServer(app) as server:
        origin = str(server.make_url('')).rstrip('/')
        for name, value in vars(endpoints).items():
            if isinstance(value, str) and value.startswith(REAL_API_ORIGIN):
                monkeypatch.setattr(endpoints, name, origin + value.removeprefix(REAL_API_ORIGIN))

        yield api

    assert not api.unexpected, f'Requests without a queued response: {api.unexpected}'
    assert not api.unused(), f'Queued responses that were never requested: {api.unused()}'
