"""Read-only Xbox public profile lookup through OpenXBL."""

from dataclasses import dataclass
from enum import Enum
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


class ProfileStatus(str, Enum):
    TAKEN = "TAKEN"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class ProfileLookupResult:
    gamertag: str
    status: ProfileStatus
    note: str


class ProfileLookupError(RuntimeError):
    """The profile provider could not provide a trustworthy result."""


_MIN_REQUEST_INTERVAL = 25.0
_TIMING_FILE = Path(__file__).resolve().parent.parent / "data" / "profile_lookup_timing.json"


def seconds_until_next_lookup(now=None) -> float:
    """Return the remaining local cooldown, including across app restarts."""
    now = time.time() if now is None else float(now)
    try:
        previous = float(json.loads(_TIMING_FILE.read_text(encoding="utf-8"))["last_request"])
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return 0.0
    return max(0.0, _MIN_REQUEST_INTERVAL - (now - previous))


def mark_lookup_request(now=None) -> None:
    """Persist the last request time without storing the searched gamertag."""
    now = time.time() if now is None else float(now)
    _TIMING_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = _TIMING_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps({"last_request": now}), encoding="utf-8")
    temporary.replace(_TIMING_FILE)


def lookup_profile(gamertag: str, api_key: str, opener=urlopen) -> ProfileLookupResult:
    """Mark a name taken only when an exact public profile match is returned."""
    if not gamertag or not gamertag.strip():
        raise ValueError("Gamertag cannot be empty.")
    if not api_key or not api_key.strip():
        raise ProfileLookupError("Add an OpenXBL API key in Settings > Checker.")

    url = "https://api.xbl.io/v2/search/" + quote(gamertag.strip(), safe="")
    request = Request(
        url,
        headers={
            "X-Authorization": api_key.strip(),
            "Accept": "application/json",
            "User-Agent": "Toolsy/1.0",
        },
    )
    try:
        with opener(request, timeout=15) as response:
            if response.status != 200:
                raise ProfileLookupError(
                    f"OpenXBL returned HTTP {response.status}; no status was inferred."
                )
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        detail = {
            401: "OpenXBL rejected the API key. Update it in Settings > Checker.",
            403: "OpenXBL denied this lookup. Check the key and account status.",
            429: "OpenXBL rate limit reached. Wait before checking more names.",
        }.get(error.code, f"OpenXBL returned HTTP {error.code}; no status was inferred.")
        raise ProfileLookupError(detail) from error
    except (URLError, TimeoutError, OSError) as error:
        raise ProfileLookupError(f"OpenXBL could not be reached: {error}") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProfileLookupError("OpenXBL returned an unreadable response.") from error

    if not isinstance(payload, dict) or not isinstance(payload.get("content"), dict):
        raise ProfileLookupError("OpenXBL returned an unreadable profile response.")
    people = payload["content"].get("people")
    if not isinstance(people, list):
        raise ProfileLookupError("OpenXBL response did not contain profile results.")

    wanted = gamertag.strip().casefold()
    exact_match = any(
        isinstance(person, dict)
        and isinstance(person.get("gamertag"), str)
        and person["gamertag"].strip().casefold() == wanted
        for person in people
    )
    if exact_match:
        return ProfileLookupResult(
            gamertag.strip(), ProfileStatus.TAKEN,
            "Exact public Xbox profile found. This name is in use.",
        )
    return ProfileLookupResult(
        gamertag.strip(), ProfileStatus.UNKNOWN,
        "No exact public profile found. This does not confirm the name is available.",
    )
