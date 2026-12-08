"""The SEC contact comes from the operator's environment, never from source."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import sec_client  # noqa: E402


class UserAgentTests(unittest.TestCase):

    def test_a_network_fetch_without_a_contact_is_refused_before_any_request(self):
        with mock.patch.dict(os.environ, {sec_client.SEC_USER_AGENT_ENV_VAR: ""}), \
                mock.patch("urllib.request.urlopen") as urlopen, \
                tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(sec_client.SecRequestError):
                sec_client.fetch_company_facts(1, Path(tmp) / "x.json", force_refresh=True)
            urlopen.assert_not_called()

    def test_the_configured_contact_is_what_is_sent(self):
        with mock.patch.dict(os.environ, {sec_client.SEC_USER_AGENT_ENV_VAR: "Tester t@example.com"}):
            self.assertEqual(sec_client._user_agent(), "Tester t@example.com")

    def test_a_cached_run_never_needs_the_contact(self):
        with mock.patch.dict(os.environ, {sec_client.SEC_USER_AGENT_ENV_VAR: ""}), \
                tempfile.TemporaryDirectory() as tmp:
            cached = Path(tmp) / "x.json"
            cached.write_text('{"ok": true}', newline="\n")
            self.assertEqual(sec_client.fetch_company_facts(1, cached), {"ok": True})

    def test_no_contact_is_hardcoded_in_source(self):
        source = Path(sec_client.__file__).read_text(encoding="utf-8")
        self.assertNotRegex(source, r"[\w.+-]+@[\w-]+\.[\w.]+")


if __name__ == "__main__":
    unittest.main()
