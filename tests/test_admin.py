import json
import unittest
from functools import partial
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlencode

from admin_auth import ADMIN_USERNAME, SESSION_SECONDS, AdminSessions
from slides import SlideStore
from start import ClockRequestHandler, ThreadingHTTPServer


class AdminAccessTests(unittest.TestCase):
    def setUp(self):
        public = Path(__file__).resolve().parents[1] / "public"
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(ClockRequestHandler, directory=public))
        self.addCleanup(self.server.server_close)
        self.server.sessions = AdminSessions()
        self.server.slides = SlideStore(public, Path(directory.name))
        worker = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, **headers):
        client = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            client.request(method, path, body, headers)
            response = client.getresponse()
            return response.status, response.headers, response.read()
        finally:
            client.close()

    def login(self, password, kiosk=False):
        path = "/login?kiosk=1" if kiosk else "/login"
        fields = urlencode({"username": ADMIN_USERNAME, "password": password})
        return self.request("POST", path, fields, **{"Content-Type": "application/x-www-form-urlencoded"})

    def test_guests_can_read_clock_but_cannot_open_editor_or_write(self):
        for path in ("/", "/api/slides", "/login"):
            self.assertEqual(self.request("GET", path)[0], 200)
        status, headers, _ = self.request("HEAD", "/manage.html?kiosk=1")
        self.assertEqual((status, headers["Location"]), (303, "/login?kiosk=1"))
        for method, path in (("POST", "/api/slides"), ("PUT", "/api/slides/cohort-welcome")):
            status, _, _ = self.request(method, path, Cookie="screen_clock_admin=unissued")
            self.assertEqual(status, 401)
        status, headers, html = self.login("incorrect-test-password")
        self.assertEqual(status, 401)
        self.assertIsNone(headers["Set-Cookie"])
        self.assertIn('type="password"', html.decode())

    def test_session_allows_saving_and_logout_revokes_it(self):
        with patch("admin_auth.valid_credentials", return_value=True) as check:
            status, headers, _ = self.login("test-only", kiosk=True)
        check.assert_called_once_with(ADMIN_USERNAME, "test-only")
        self.assertEqual((status, headers["Location"]), (303, "/manage.html?kiosk=1"))
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", headers["Set-Cookie"])
        status, headers, editor = self.request("GET", "/manage.html?kiosk=1", Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn('action="/logout?kiosk=1"', editor.decode())

        payload = json.dumps({"caption": "저장 확인", "clock": {"x": 0, "y": 100}})
        path = "/api/slides/cohort-welcome"
        self.assertEqual(self.request("PUT", path, payload, Cookie=cookie, Origin="http://other.invalid")[0], 403)
        self.assertEqual(self.request("PUT", path, payload, Cookie=cookie)[0], 200)
        status, headers, _ = self.request("POST", "/logout?kiosk=1", Cookie=cookie)
        self.assertEqual((status, headers["Location"]), (303, "/login?kiosk=1"))
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.assertEqual(self.request("PUT", path, payload, Cookie=cookie)[0], 401)

    def test_server_expires_sessions(self):
        with patch("admin_auth.monotonic", return_value=100), patch("admin_auth.valid_credentials", return_value=True):
            token = self.server.sessions.login(ADMIN_USERNAME, "test-only", "localhost", None)
            self.assertTrue(self.server.sessions.active(token))
        with patch("admin_auth.monotonic", return_value=100 + SESSION_SECONDS):
            self.assertFalse(self.server.sessions.active(token))

    def test_create_caption_then_attach_and_remove_photo(self):
        with patch("admin_auth.valid_credentials", return_value=True):
            cookie = self.login("test-only")[1]["Set-Cookie"].split(";", 1)[0]
        caption = {"type": "caption", "text": "공개 안내", "position": {"x": 20, "y": 65}}
        settings = json.dumps({"items": [caption]})
        headers = {"Cookie": cookie, "Content-Type": "application/json"}
        status, _, body = self.request("POST", "/api/slides", settings, **headers)
        self.assertEqual(status, 201)
        key = json.loads(body)["id"]
        url = f"/api/slides/{key}"
        image = (Path(__file__).resolve().parents[1] / "public/photos/jeju.webp").read_bytes()
        multipart = (b'--upload\r\nContent-Disposition: form-data; name="photo"; filename="test.webp"\r\n'
                     b'Content-Type: image/webp\r\n\r\n' + image +
                     b'\r\n--upload\r\nContent-Disposition: form-data; name="settings"\r\n\r\n' +
                     json.dumps({"items": [{"type": "photo"}, caption]}).encode() + b'\r\n--upload--\r\n')
        status, _, body = self.request("PUT", url, multipart, Cookie=cookie, **{"Content-Type": "multipart/form-data; boundary=upload"})
        self.assertEqual(status, 200)
        src = json.loads(body)["slide"]["items"][0]["src"]
        self.assertEqual(self.request("GET", src)[2], image)
        self.assertEqual(self.request("PUT", url, settings, **headers)[0], 200)
        self.assertEqual(self.request("GET", src)[0], 404)
        public = json.loads(self.request("GET", "/api/slides")[2])
        self.assertEqual(next(s["items"] for s in public if s["id"] == key), [caption])

    def test_upload_with_display_name_then_rename_the_playing_slide(self):
        with patch("admin_auth.valid_credentials", return_value=True):
            cookie = self.login("test-only")[1]["Set-Cookie"].split(";", 1)[0]
        image = (Path(__file__).resolve().parents[1] / "public/photos/jeju.webp").read_bytes()
        settings = {"uploadId": "e" * 32, "name": "  제주 일정  ", "items": [{"type": "photo"}]}
        multipart = (b'--upload\r\nContent-Disposition: form-data; name="photo"; filename="IMG_0712.webp"\r\n'
                     b'Content-Type: image/webp\r\n\r\n' + image +
                     b'\r\n--upload\r\nContent-Disposition: form-data; name="settings"\r\n\r\n' +
                     json.dumps(settings).encode() + b'\r\n--upload--\r\n')
        headers = {"Cookie": cookie, "Content-Type": "multipart/form-data; boundary=upload"}
        status, _, body = self.request("POST", "/api/slides", multipart, **headers)
        self.assertEqual(status, 201)
        original = json.loads(body)["slide"]
        self.assertEqual(original["name"], "제주 일정")

        url = "/api/slides/" + original["id"]
        status, _, body = self.request("PUT", url, json.dumps({"name": "오후 산책"}), Cookie=cookie,
                                       **{"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        renamed = {**original, "name": "오후 산책"}
        self.assertEqual(json.loads(body)["slide"], renamed)
        self.assertEqual(self.request("GET", original["src"])[2], image)
        for path in ("/api/slides", "/api/admin/slides"):
            self.assertEqual(json.loads(self.request("GET", path, Cookie=cookie)[2])[-1], renamed)
        self.assertEqual(json.loads(self.request("POST", "/api/slides", multipart, **headers)[2])["slide"], renamed)

        cleared = self.server.slides.save(original["id"], {"name": " "})
        self.assertEqual(cleared["name"], "IMG_0712")

    def test_playlist_permissions_order_hidden_photos_and_deletion(self):
        key = "campus-hours-dec-11"
        url = "/api/admin/slides/" + key
        headers = {"Content-Type": "application/json"}
        patch_body = json.dumps({"visible": False, "before": "moraine-lake"})
        self.assertEqual(self.request("GET", "/api/admin/slides")[0], 401)
        for method in ("PATCH", "DELETE"):
            self.assertEqual(self.request(method, url, patch_body, **headers)[0], 401)
        with patch("admin_auth.valid_credentials", return_value=True):
            cookie = self.login("test-only")[1]["Set-Cookie"].split(";", 1)[0]
        headers["Cookie"] = cookie
        for method in ("PATCH", "DELETE"):
            self.assertEqual(self.request(method, url, patch_body, Origin="http://other.invalid", **headers)[0], 403)
        photo = self.server.slides.save(key, {"items": [{"type": "photo"}]}, ("사진", "image/webp", b"fixture"))
        src = photo["items"][0]["src"]
        status, _, data = self.request("PATCH", url, patch_body, **headers)
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(data)["slides"][0]["visible"])
        for visitor in ({}, {"Cookie": cookie}):
            self.assertNotIn(key, [s["id"] for s in json.loads(self.request("GET", "/api/slides", **visitor)[2])])
        self.assertEqual(json.loads(self.request("GET", "/api/admin/slides", Cookie=cookie)[2])[0]["id"], key)
        self.assertEqual(self.request("GET", src)[0], 404)
        self.assertEqual(self.request("GET", src, Cookie=cookie)[2], b"fixture")
        self.assertEqual(self.request("PATCH", url, json.dumps({"visible": True}), **headers)[0], 200)
        self.assertEqual(json.loads(self.request("GET", "/api/slides")[2])[0]["id"], key)
        self.assertEqual(self.request("GET", src)[0], 200)
        self.assertEqual(self.request("DELETE", url, Cookie=cookie)[0], 200)
        self.assertEqual(self.request("PATCH", url, patch_body, **headers)[0], 404)
        self.assertEqual(self.request("GET", src, Cookie=cookie)[0], 404)
