"""Launcher checks. Run from the project root with python3 -m unittest discover -s scripts."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, call, patch

from scripts import dev


class StartupTests(unittest.TestCase):
    def test_api_waits_for_an_appropriate_response(self):
        api = Mock()
        api.poll.return_value = None
        ok = {"status": "ok", "service": "cloudpulse-api", "version": "1"}
        replies = [{}, {**ok, "status": "starting"}, {**ok, "service": "other"}, ok, ok]
        with (
            patch.object(dev, "local_json", side_effect=replies) as request,
            patch("time.sleep"),
            redirect_stdout(io.StringIO()),
        ):
            dev.wait_for_api(api, 8105, "1")
            self.assertEqual(request.call_args_list, [call(8105, "/health")] * 4)
            with self.assertRaisesRegex(SystemExit, "version"):
                dev.wait_for_api(api, 8105, "2")

    def test_startup_failure_does_not_wait_forever(self):
        api = Mock()
        with redirect_stdout(io.StringIO()):
            api.poll.return_value = 1
            with self.assertRaisesRegex(SystemExit, "FastAPI exited"):
                dev.wait_for_api(api, 8105, "1")
            with (
                patch("time.monotonic", side_effect=[0, 121]),
                self.assertRaisesRegex(SystemExit, "120 seconds"),
            ):
                dev.wait_for_api(api, 8105, "1")

    def test_open_options_are_local_and_exclusive(self):
        for flags in (["--open-assistant"], ["--host", "0.0.0.0"]):
            with (
                patch("sys.argv", ["dev.py", "--open-costs", *flags]),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as exc,
            ):
                dev.main()
            self.assertEqual(exc.exception.code, 2)

    def test_page_checks_are_example_only(self):
        with patch.object(dev, "local_json") as get:
            get.return_value = {"source": "example", "daily": [{"date": "2026-01-01"}]}
            self.assertTrue(dev.page_ready(3005, "costs"))
            get.assert_called_once_with(3005, "/api/v1/costs/report", body=b'{"source":"example"}')
            get.return_value = {"source": "upload", "daily": [{}]}
            self.assertFalse(dev.page_ready(3005, "costs"))
            get.return_value = {"source": "example", "incidents": [{"id": "SIM-0001"}]}
            self.assertTrue(dev.page_ready(3005, "assistant"))
            get.assert_called_with(3005, "/api/v1/assistant/example/incidents")

    def test_operations_pages_wait_for_the_session_endpoint(self):
        with patch.object(dev, "local_json") as get:
            for page in ("deployments", "devices"):
                get.return_value = {}
                self.assertFalse(dev.page_ready(3005, page))
                get.return_value = {"required": True, "role": None}
                self.assertTrue(dev.page_ready(3005, page))
                get.assert_called_with(3005, "/api/v1/auth/session")
