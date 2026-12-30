import http.server
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from lint_zh import main as lint_main  # noqa: E402
from update_check import check_for_update, load_installed_release, set_update_preference  # noqa: E402


class TestUpdateCheck(unittest.TestCase):
    def test_version_json_is_valid_semver(self) -> None:
        version, releases_url = load_installed_release(ROOT / "version.json")
        self.assertIsNotNone(version)
        self.assertRegex(version or "", r"^\d+\.\d+\.\d+$")
        self.assertTrue(releases_url.startswith("https://github.com/"))

    def test_disabled_env_skips_network_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache = Path(td) / "cache.json"
            with mock.patch.dict(os.environ, {"ZH_WRITING_UPDATE_CHECK_DISABLED": "1"}, clear=False):
                res = check_for_update(cache_path=cache, manifest_url="http://127.0.0.1:1/unreachable")
            self.assertEqual(res["status"], "disabled")
            self.assertFalse(res["noticeRequired"])
            self.assertFalse(cache.exists())

    def test_network_cache_snooze_ignore_and_backoff_lifecycle(self) -> None:
        state = {"version": "9.9.0", "hits": 0, "delay": 0.0}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                state["hits"] += 1
                if state["delay"]:
                    time.sleep(state["delay"])
                body = json.dumps({"version": state["version"]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{port}/version.json"

        try:
            with tempfile.TemporaryDirectory() as td:
                td_path = Path(td)
                cache = td_path / "cache.json"
                sample = td_path / "doc.md"
                sample.write_text("这是干净的中文说明。\n", encoding="utf-8")

                env = {
                    "ZH_WRITING_UPDATE_CACHE": str(cache),
                    "ZH_WRITING_UPDATE_MANIFEST_URL": url,
                }
                with mock.patch.dict(os.environ, env, clear=False):
                    os.environ.pop("ZH_WRITING_UPDATE_CHECK_DISABLED", None)

                    # 1. Fresh check via lint_zh --format json discovers 9.9.0
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        rc = lint_main([str(sample), "--format", "json"])
                    self.assertEqual(rc, 0)
                    payload = json.loads(buf.getvalue())
                    self.assertEqual(payload["update"]["status"], "update_available")
                    self.assertEqual(payload["update"]["availableVersion"], "9.9.0")
                    self.assertEqual(payload["update"]["source"], "network")
                    self.assertTrue(payload["update"]["noticeRequired"])
                    self.assertEqual(state["hits"], 1)

                    # 2. Text mode hits 24h cache (0 new HTTP hits) and prints one notice line
                    buf_text = io.StringIO()
                    with redirect_stdout(buf_text):
                        rc_text = lint_main([str(sample)])
                    self.assertEqual(rc_text, 0)
                    self.assertIn("[UPDATE] zh-natural-writing", buf_text.getvalue())
                    self.assertIn("9.9.0", buf_text.getvalue())
                    self.assertEqual(state["hits"], 1)

                    # 3. --no-update-check omits update field in JSON and notice in text
                    buf_no = io.StringIO()
                    with redirect_stdout(buf_no):
                        rc_no = lint_main([str(sample), "--format", "json", "--no-update-check"])
                    self.assertEqual(rc_no, 0)
                    self.assertNotIn("update", json.loads(buf_no.getvalue()))

                    # 4. --snooze-update suppresses 9.9.0 notice
                    buf_snz = io.StringIO()
                    with redirect_stdout(buf_snz):
                        rc_snz = lint_main(["--snooze-update", "9.9.0"])
                    self.assertEqual(rc_snz, 0)
                    self.assertEqual(json.loads(buf_snz.getvalue())["status"], "snoozed")

                    res_snz = check_for_update(cache_path=cache, manifest_url=url)
                    self.assertFalse(res_snz["noticeRequired"])
                    self.assertEqual(res_snz["reason"], "snoozed")

                    # 5. --ignore-update suppresses exact 9.9.0, but 9.9.1 notifies once cache expires
                    buf_ign = io.StringIO()
                    with redirect_stdout(buf_ign):
                        rc_ign = lint_main(["--ignore-update", "9.9.0"])
                    self.assertEqual(rc_ign, 0)
                    self.assertEqual(json.loads(buf_ign.getvalue())["status"], "ignored")

                    res_ign = check_for_update(cache_path=cache, manifest_url=url)
                    self.assertFalse(res_ign["noticeRequired"])
                    self.assertEqual(res_ign["reason"], "ignored")

                    cached_state = json.loads(cache.read_text(encoding="utf-8"))
                    cached_state["nextCheckAt"] = 0
                    cache.write_text(json.dumps(cached_state), encoding="utf-8")
                    state["version"] = "9.9.1"

                    res_new = check_for_update(cache_path=cache, manifest_url=url)
                    self.assertTrue(res_new["noticeRequired"])
                    self.assertEqual(res_new["availableVersion"], "9.9.1")
                    self.assertEqual(state["hits"], 2)

                    # 6. Timeout enters failure backoff without blocking subsequent calls
                    cache_to = td_path / "cache_timeout.json"
                    state["delay"] = 0.35
                    res_to = check_for_update(cache_path=cache_to, manifest_url=url, timeout=0.1)
                    self.assertEqual(res_to["status"], "unavailable")
                    self.assertFalse(res_to["noticeRequired"])
                    hits_after_timeout = state["hits"]
                    res_bo = check_for_update(cache_path=cache_to, manifest_url=url, timeout=0.1)
                    self.assertEqual(res_bo["reason"], "backoff")
                    self.assertEqual(state["hits"], hits_after_timeout)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_invalid_preference_version_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                set_update_preference("ignore", "not-a-version", cache_path=Path(td) / "cache.json")


if __name__ == "__main__":
    unittest.main()
