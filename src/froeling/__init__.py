"""Fröling connect API Wrapper.

This library is an unofficial API wrapper for the Fröling Web Portal (https://connect-web.froeling.com/).
Some features are not yet implemented, like remote ignition for example.

Github and documentation: https://github.com/Layf21/froeling-connect
"""

from froeling.client import Froeling
from froeling.datamodels import (
    Address,
    Component,
    Facility,
    NotificationDetails,
    NotificationOverview,
    Parameter,
    TimeWindowDay,
    TimeWindowPhase,
    TimeWindows,
    UserData,
    Weekday,
)
from froeling.session import Session

__all__ = [
    'Address',
    'Component',
    'Facility',
    'Froeling',
    'NotificationDetails',
    'NotificationOverview',
    'Parameter',
    'Session',
    'TimeWindowDay',
    'TimeWindowPhase',
    'TimeWindows',
    'UserData',
    'Weekday',
]
