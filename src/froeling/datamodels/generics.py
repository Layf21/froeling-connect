"""Generic datamodels used in multiple places/endpoints."""

import warnings
from dataclasses import dataclass, field
from typing import Any

__all__ = ['Address']

_MOVED_TO_TIMEWINDOW = ('TimeWindowDay', 'TimeWindowPhase', 'Weekday')


def __getattr__(name: str) -> Any:
    """Deprecated re-exports of the time window types, which moved to `froeling.datamodels.timewindow`."""
    if name in _MOVED_TO_TIMEWINDOW:
        warnings.warn(
            f'Importing {name} from froeling.datamodels.generics is deprecated, '
            f'import it from froeling.datamodels.timewindow instead.',
            DeprecationWarning,
            stacklevel=2,
        )
        from froeling.datamodels import timewindow  # noqa: PLC0415

        return getattr(timewindow, name)
    msg = f'module {__name__!r} has no attribute {name!r}'
    raise AttributeError(msg)


@dataclass(frozen=True)
class Address:
    """Represents a physical mailing address.

    Attributes:
        street (str): Street name and number.
        zip (int): Postal code.
        city (str): City name.
        country (str): Country name.
        raw (dict): Raw data as received from the API.

    """

    street: str | None
    zip: int | None
    city: str | None
    country: str | None
    raw: dict = field(repr=False, default_factory=dict)

    @staticmethod
    def _from_dict(obj: dict) -> 'Address':
        street = obj.get('street')
        zipcode = obj.get('zip')
        city = obj.get('city')
        country = obj.get('country')
        return Address(street, zipcode, city, country, obj)
