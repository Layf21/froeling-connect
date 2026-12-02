"""Guards for the endpoint constants and the way tests redirect them."""

from pathlib import Path

import pytest

from froeling import endpoints

REAL_API_ORIGIN = 'https://connect-api.froeling.com'
SRC = Path(__file__).parent.parent / 'src' / 'froeling'


def endpoint_constants() -> dict[str, str]:
    return {name: value for name, value in vars(endpoints).items() if name.isupper() and isinstance(value, str)}


def test_endpoints_point_at_real_api():
    constants = endpoint_constants()
    assert constants
    for name, value in constants.items():
        assert value.startswith(REAL_API_ORIGIN + '/'), name


def test_src_reads_endpoints_as_module_attributes():
    """The fake_api fixture patches `froeling.endpoints` in place, which only works while
    the library looks endpoints up as `endpoints.NAME` at call time."""
    offenders = [str(p) for p in SRC.rglob('*.py') if 'from froeling.endpoints import' in p.read_text()]
    assert not offenders


@pytest.mark.asyncio
async def test_fake_api_redirects_endpoints(fake_api):
    for name, value in endpoint_constants().items():
        assert not value.startswith(REAL_API_ORIGIN), name
