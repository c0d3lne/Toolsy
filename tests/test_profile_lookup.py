"""Offline tests for conservative public profile lookups."""

import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from toolsy_core.profile_lookup import (
    ProfileLookupError,
    ProfileStatus,
    lookup_profile,
    mark_lookup_request,
    seconds_until_next_lookup,
)


class FakeResponse:
    status = 200

    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


class ProfileLookupTests(unittest.TestCase):
    def test_exact_case_insensitive_profile_match_means_taken(self):
        result = lookup_profile(
            "Mixed Name", "key",
            opener=lambda *_args, **_kwargs: FakeResponse({
                "content": {"people": [{"gamertag": "MIXED NAME"}]}
            }),
        )
        self.assertEqual(result.status, ProfileStatus.TAKEN)

    def test_fuzzy_non_exact_match_stays_unknown(self):
        result = lookup_profile(
            "Nova", "key",
            opener=lambda *_args, **_kwargs: FakeResponse({
                "content": {"people": [{"gamertag": "Nova Player"}]}
            }),
        )
        self.assertEqual(result.status, ProfileStatus.UNKNOWN)
        self.assertIn("does not confirm", result.note)

    def test_empty_results_stay_unknown(self):
        result = lookup_profile(
            "NotFound", "key",
            opener=lambda *_args, **_kwargs: FakeResponse({"content": {"people": []}}),
        )
        self.assertEqual(result.status, ProfileStatus.UNKNOWN)

    def test_malformed_provider_response_is_error_not_unknown(self):
        with self.assertRaises(ProfileLookupError):
            lookup_profile(
                "Nova", "key",
                opener=lambda *_args, **_kwargs: FakeResponse({"content": {}}),
            )

    def test_rate_limit_is_reported_and_not_converted_to_unknown(self):
        def limited(*_args, **_kwargs):
            raise HTTPError("https://api.xbl.io", 429, "limited", {}, None)

        with self.assertRaisesRegex(ProfileLookupError, "rate limit"):
            lookup_profile("Nova", "key", opener=limited)

    def test_search_query_is_encoded_and_key_is_header_only(self):
        captured = {}

        def opener(request, **_kwargs):
            captured["url"] = request.full_url
            captured["key"] = request.get_header("X-authorization")
            return FakeResponse({"content": {"people": []}})

        lookup_profile("A B/C", "secret", opener=opener)
        self.assertIn("A%20B%2FC", captured["url"])
        self.assertEqual(captured["key"], "secret")

    def test_local_request_cooldown_survives_app_restarts_without_saving_names(self):
        with tempfile.TemporaryDirectory() as directory:
            timing_file = Path(directory) / "timing.json"
            with patch("toolsy_core.profile_lookup._TIMING_FILE", timing_file):
                mark_lookup_request(now=1000)
                self.assertEqual(seconds_until_next_lookup(now=1000), 25)
                self.assertAlmostEqual(seconds_until_next_lookup(now=1020), 5)
                self.assertEqual(seconds_until_next_lookup(now=1025), 0)
                self.assertEqual(json.loads(timing_file.read_text()), {"last_request": 1000.0})


if __name__ == "__main__":
    unittest.main()
