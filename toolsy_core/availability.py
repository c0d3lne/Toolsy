"""Best-effort online availability checks for gamertags.

These checks read public web pages. They are not official Xbox results.
A name is only marked AVAILABLE when both checked sites say it is not found.
"""

import time  # noqa: F401  (kept for future use)
from dataclasses import dataclass
from enum import Enum
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}
TIMEOUT_SECONDS = 10


class AvailabilityStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    TAKEN = "TAKEN"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class AvailabilityResult:
    gamertag: str
    availability_status: AvailabilityStatus
    reason: str


def _xboxgamertag_lookup(gamertag):
    """Return True (found), False (not found) or None (could not tell)."""
    url = f"https://xboxgamertag.com/search/{quote(gamertag)}"
    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT_SECONDS)
    except requests.RequestException:
        return None
    if response.status_code != 200:
        return None

    soup = BeautifulSoup(response.text, "html.parser")
    not_found = soup.find(
        "h1",
        string=lambda text: bool(text) and "doesn" in text and "exist" in text,
    )
    if not_found:
        return False
    if soup.find("span", string="Gamerscore"):
        return True
    return None


def _trueachievements_lookup(gamertag):
    """Return True (found), False (not found) or None (could not tell)."""
    url = f"https://www.trueachievements.com/gamer/{quote(gamertag)}"
    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT_SECONDS)
    except requests.RequestException:
        return None
    if response.status_code == 404:
        return False
    if response.status_code != 200:
        return None

    soup = BeautifulSoup(response.text, "html.parser")
    if soup.select_one("div.tabs li.tab_green span"):
        return True
    return None


def check_availability(gamertag):
    """Check one already-formatted gamertag against both public sites."""
    xbox = _xboxgamertag_lookup(gamertag)
    achievements = _trueachievements_lookup(gamertag)

    if xbox is True or achievements is True:
        return AvailabilityResult(
            gamertag, AvailabilityStatus.TAKEN,
            "Found on xboxgamertag.com or TrueAchievements.",
        )
    if xbox is False and achievements is False:
        return AvailabilityResult(
            gamertag, AvailabilityStatus.AVAILABLE,
            "Not found on the checked sites. Not confirmed by Xbox.",
        )
    return AvailabilityResult(
        gamertag, AvailabilityStatus.UNKNOWN,
        "Sites could not confirm (blocked, offline, or page layout changed).",
    )