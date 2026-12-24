import http.client
import json
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path

import generate_character_sheet as sheet
import themes
import webui

MINIMAL_ACTOR = {
    "name": "Web Cleric",
    "type": "character",
    "system": {
        "abilities": {k: {"value": v} for k, v in
                      {"str": 10, "dex": 14, "con": 12, "int": 10, "wis": 16, "cha": 8}.items()},
        "attributes": {"ac": {"value": 13}, "hp": {"value": 20, "max": 20, "temp": 0},
                       "init": {"bonus": 0}, "inspiration": False},
        "details": {"xp": {"value": 900}, "biography": {"value": ""}},
        "skills": {}, "tools": {},
        "traits": {"size": "med", "armorProf": {"value": ["lgt"]},
                   "weaponProf": {"value": ["sim"]}, "languages": {"value": ["common"]}},
        "spells": {"spell1": {"max": 2, "value": 2}},
        "currency": {"gp": 5},
    },
    "items": [
        {"name": "Cleric", "type": "class", "system": {"levels": 3, "hd": {"denomination": "d8", "spent": 0}}},
    ],
}


class HelperTests(unittest.TestCase):
    def setUp(self) -> None:
        webui.STATE.context = None

    def test_load_actor_returns_summary_and_sets_state(self) -> None:
        summary = webui.load_actor(MINIMAL_ACTOR)
        self.assertEqual(summary["name"], "Web Cleric")
        self.assertEqual(summary["default_theme"], "cleric")
        self.assertIsNotNone(webui.STATE.context)

    def test_theme_list_covers_all_registered_themes(self) -> None:
        listed = webui.theme_list()
        self.assertEqual(len(listed), len(themes.THEMES))
        self.assertTrue(all("light_accent" in t for t in listed))

    def test_render_preview_applies_decoration_and_mode(self) -> None:
        webui.load_actor(MINIMAL_ACTOR)
        html = webui.render_preview("nord", "dark")
        self.assertIn("<!doctype html>", html)
        self.assertIn("sheet-palette-nord", html)
        self.assertIn('initialTheme = "dark"', html)  # dark mode baked in
        self.assertIn(".sheet-toolbar{display:none", html)  # toolbar hidden in preview

    def test_render_preview_without_actor_raises(self) -> None:
        with self.assertRaises(ValueError):
            webui.render_preview("ledger", None)

    def test_generate_files_writes_html(self) -> None:
        webui.load_actor(MINIMAL_ACTOR)
        with tempfile.TemporaryDirectory() as tmp:
            result = webui.generate_files("ledger", None, "a4", True, want_pdf=False, output_dir=Path(tmp))
            self.assertIn("html", result)
            self.assertNotIn("pdf", result)
            self.assertTrue((Path(tmp) / result["html"]).is_file())

    def test_generate_files_pdf_soft_fails_without_browser(self) -> None:
        webui.load_actor(MINIMAL_ACTOR)
        original = sheet.detect_print_browser
        sheet.detect_print_browser = lambda: None
        try:
            with tempfile.TemporaryDirectory() as tmp:
                result = webui.generate_files("ledger", None, "a4", True, want_pdf=True, output_dir=Path(tmp))
            self.assertIn("pdf_error", result)
            self.assertIn("html", result)  # HTML still produced
        finally:
            sheet.detect_print_browser = original


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        webui.OUTPUT_DIR = Path(self.tmp.name)
        webui.STATE.context = None
        self.httpd = webui._make_server("127.0.0.1", 0)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def _req(self, method: str, path: str, body=None, req_headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=body, headers=req_headers or {})
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, data

    def test_index_and_themes(self) -> None:
        status, headers, body = self._req("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        self.assertIn(b"char2pdf", body)

        status, _, body = self._req("GET", "/themes")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)), len(themes.THEMES))

    def test_preview_requires_actor(self) -> None:
        status, _, _ = self._req("GET", "/preview?theme=ledger")
        self.assertEqual(status, 400)

    def test_full_upload_preview_generate_download_flow(self) -> None:
        status, _, body = self._req("POST", "/actor", json.dumps(MINIMAL_ACTOR))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["default_theme"], "cleric")

        # `palette` selects the theme; `theme` carries the color mode (so the
        # sheet's own ?theme override applies it). They must not collide.
        status, headers, body = self._req("GET", "/preview?palette=kanagawa&theme=dark")
        self.assertEqual(status, 200)
        self.assertIn(b"sheet-palette-kanagawa", body)
        self.assertIn(b'initialTheme = "dark"', body)

        status, _, body = self._req("POST", "/generate",
                                    json.dumps({"theme": "kanagawa", "paper": "letter",
                                                "footer": False, "pdf": False}))
        self.assertEqual(status, 200)
        name = json.loads(body)["html"]

        status, headers, body = self._req("GET", "/download/" + name)
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertGreater(len(body), 0)

    def test_names_in_other_scripts_can_be_downloaded(self) -> None:
        self._req("POST", "/actor", json.dumps({**MINIMAL_ACTOR, "name": "Ярослав"}))
        status, _, body = self._req("POST", "/generate", json.dumps({"theme": "nord"}))
        self.assertEqual(status, 200)
        name = json.loads(body)["html"]
        self.assertTrue(name.startswith("ярослав"))
        status, headers, _ = self._req("GET", "/download/" + urllib.parse.quote(name))
        self.assertEqual(status, 200)
        self.assertIn("filename*=UTF-8''%D1%8F", headers["Content-Disposition"])

    def test_upload_reports_notices_and_preview_is_read_only(self) -> None:
        _, _, body = self._req("POST", "/actor", json.dumps({**MINIMAL_ACTOR, "type": "npc"}))
        self.assertIn("npc", json.loads(body)["notices"][0])
        _, _, body = self._req("GET", "/preview?palette=nord")
        self.assertIn(b"<body inert ", body)

    def test_download_rejects_traversal(self) -> None:
        status, _, _ = self._req("GET", "/download/../webui.py")
        self.assertEqual(status, 404)

    def test_invalid_actor_json_returns_400(self) -> None:
        status, _, _ = self._req("POST", "/actor", b"{not json")
        self.assertEqual(status, 400)

    def test_generate_rejects_bad_mode(self) -> None:
        self._req("POST", "/actor", json.dumps(MINIMAL_ACTOR))
        status, _, _ = self._req("POST", "/generate", json.dumps({"theme": "ledger", "mode": "neon"}))
        self.assertEqual(status, 400)

    def test_foreign_host_header_is_rejected(self) -> None:
        # DNS rebinding points a public hostname at 127.0.0.1; the Host check
        # must refuse anything but this server's own address.
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", "/", headers={"Host": "evil.example"})
            resp = conn.getresponse()
            resp.read()
            self.assertEqual(resp.status, 403)
        finally:
            conn.close()

    def test_cross_origin_post_is_rejected(self) -> None:
        # A hostile page can POST to 127.0.0.1 without a CORS preflight; the
        # Origin header gives it away.
        status, _, _ = self._req("POST", "/actor", json.dumps(MINIMAL_ACTOR),
                                 req_headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403)

    def test_same_origin_post_is_accepted(self) -> None:
        origin = f"http://127.0.0.1:{self.port}"
        status, _, _ = self._req("POST", "/actor", json.dumps(MINIMAL_ACTOR),
                                 req_headers={"Origin": origin})
        self.assertEqual(status, 200)

    def test_oversized_body_is_rejected_with_413(self) -> None:
        original = webui.MAX_BODY_BYTES
        webui.MAX_BODY_BYTES = 16
        try:
            status, _, _ = self._req("POST", "/actor", json.dumps(MINIMAL_ACTOR))
        finally:
            webui.MAX_BODY_BYTES = original
        self.assertEqual(status, 413)

    def test_malformed_content_length_returns_400(self) -> None:
        status, _, _ = self._req("POST", "/actor", req_headers={"Content-Length": "abc"})
        self.assertEqual(status, 400)

    def test_negative_content_length_returns_400_instead_of_hanging(self) -> None:
        # Previously rfile.read(-5) blocked until EOF; it must be rejected.
        status, _, _ = self._req("POST", "/actor", req_headers={"Content-Length": "-5"})
        self.assertEqual(status, 400)

    def test_internal_error_is_generic_and_does_not_leak_internals(self) -> None:
        self._req("POST", "/actor", json.dumps(MINIMAL_ACTOR))
        original = webui.gen._render_one_theme

        def boom(*args, **kwargs):
            raise RuntimeError("secret /home/leo/absolute/path")

        webui.gen._render_one_theme = boom
        try:
            status, _, body = self._req("POST", "/generate", json.dumps({"theme": "ledger"}))
        finally:
            webui.gen._render_one_theme = original
        self.assertEqual(status, 500)
        self.assertNotIn(b"secret", body)
        self.assertNotIn(b"/home/leo", body)
        self.assertIn(b"Something went wrong", body)


class AttachmentNameTests(unittest.TestCase):
    def test_header_breaking_characters_are_neutralized(self) -> None:
        for nasty in ('a"b\r\nc', "../../etc/passwd", "sheet?.html", ""):
            with self.subTest(name=nasty):
                cleaned = webui._attachment_name(nasty)
                self.assertTrue(all(ch.isalnum() or ch in ".-_" for ch in cleaned))
                self.assertNotEqual(cleaned, "")


if __name__ == "__main__":
    unittest.main()
