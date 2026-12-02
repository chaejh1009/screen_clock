import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import webbrowser
from functools import partial
from http import HTTPStatus
from http.client import HTTPException
from http.cookies import CookieError, SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

from admin_auth import AdminSessions, LoginThrottled, SESSION_COOKIE, SESSION_SECONDS
from slides import MAX_PHOTO_BYTES, SlideInputError, SlideOrderConflict, SlideStore, read_upload


REVIEW_URL = "https://raw.githubusercontent.com/chaejh1009/screen_clock/main/public/review.json"
REVIEW_REFRESH_SECONDS = 600
REVIEW_MAX_BYTES = 32 * 1024
TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"


def valid_review(content):
    if len(content) > REVIEW_MAX_BYTES:
        return False

    try:
        data = json.loads(content)
        project = data["project"]
        publication = data["publication"]
        checklist = project["checklist"]
        rules = publication["rules"]
        if not isinstance(checklist, list) or not checklist or not isinstance(rules, list) or not rules:
            return False

        strings = [
            project["heading"],
            project["intro"],
            publication["heading"],
            publication["titleLabel"],
            publication["titleNote"],
            *checklist,
        ]
        for rule in rules:
            strings.extend((rule["label"], rule["value"]))
        return (
            all(isinstance(value, str) and value.strip() for value in strings)
            and isinstance(publication.get("title", ""), str)
        )
    except (ValueError, KeyError, TypeError):
        return False


def read_bundled_review(path):
    try:
        with path.open("rb") as source:
            content = source.read(REVIEW_MAX_BYTES + 1)
    except OSError:
        return None
    return content if valid_review(content) else None


def sync_review(server, stop):
    while not stop.is_set():
        try:
            with urlopen(REVIEW_URL, timeout=5) as response:
                content = response.read(REVIEW_MAX_BYTES + 1)
        except (OSError, HTTPException):
            pass
        else:
            if valid_review(content):
                server.review_content = content
        stop.wait(REVIEW_REFRESH_SECONDS)


class ClockRequestHandler(SimpleHTTPRequestHandler):
    def session_token(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        entry = cookies.get(SESSION_COOKIE)
        return entry.value if entry else None

    def kiosk_query(self):
        query = parse_qs(urlsplit(self.path).query)
        return "?kiosk=1" if query.get("kiosk") == ["1"] else ""

    def admin_page(self, filename, status=HTTPStatus.OK, error=""):
        html = (TEMPLATE_DIR / filename).read_text(encoding="utf-8")
        html = html.replace("{{kiosk}}", self.kiosk_query()).replace("{{error}}", error)
        return self.content(html.encode(), "text/html; charset=utf-8", status)

    def redirect_admin(self, path, *, session=None):
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", path + self.kiosk_query())
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        if session is not None:
            max_age = SESSION_SECONDS if session else 0
            self.send_header("Set-Cookie", f"{SESSION_COOKIE}={session}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Strict")
        self.end_headers()

    def same_origin(self):
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{self.headers.get('Host')}":
            self.reply_json(HTTPStatus.FORBIDDEN, {"error": "시계를 연 주소에서 요청해 주세요."})
            return False
        return True

    def can_edit(self):
        if not self.server.sessions.active(self.session_token()):
            self.reply_json(HTTPStatus.UNAUTHORIZED, {"error": "슬라이드를 변경하려면 관리자 로그인이 필요합니다."})
            return False
        return self.same_origin()

    def login(self):
        if not self.same_origin():
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/x-www-form-urlencoded" or not 0 < size <= 4096:
                raise ValueError
            fields = parse_qs(self.rfile.read(size).decode(), max_num_fields=2, errors="strict", strict_parsing=True)
            username, = fields.get("username", [])
            password, = fields.get("password", [])
            token = self.server.sessions.login(username, password, self.client_address[0], self.session_token())
        except ValueError:
            status, error = HTTPStatus.BAD_REQUEST, "아이디와 비밀번호를 입력해 주세요."
        except LoginThrottled:
            status, error = HTTPStatus.TOO_MANY_REQUESTS, "로그인 시도가 많습니다. 1분 후 다시 시도해 주세요."
        else:
            if token:
                self.redirect_admin("/manage.html", session=token)
                return
            status, error = HTTPStatus.UNAUTHORIZED, "아이디 또는 비밀번호를 확인해 주세요."
        with self.admin_page("login.html", status, error) as body:
            self.copyfile(body, self.wfile)

    def content(self, data, media_type, status=HTTPStatus.OK):
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        return BytesIO(data)

    def send_head(self):
        path = urlsplit(self.path).path
        if path == "/manage.html":
            if self.server.sessions.active(self.session_token()):
                return self.admin_page("manage.html")
            self.redirect_admin("/login")
        elif path == "/login":
            if not self.server.sessions.active(self.session_token()):
                return self.admin_page("login.html")
            self.redirect_admin("/manage.html")
        elif path == "/review.json":
            data = self.server.review_content
            if data is not None:
                return self.content(data, "application/json; charset=utf-8")
            self.send_error(HTTPStatus.SERVICE_UNAVAILABLE)
        elif path in ("/api/slides", "/api/admin/slides"):
            admin = path == "/api/admin/slides"
            if admin and not self.server.sessions.active(self.session_token()):
                return self.json_content(HTTPStatus.UNAUTHORIZED, {"error": "관리자 로그인이 필요합니다."})
            try:
                slides = self.server.slides.list_slides(include_hidden=admin)
            except sqlite3.Error:
                self.send_error(HTTPStatus.SERVICE_UNAVAILABLE)
                return None
            return self.json_content(HTTPStatus.OK, slides)
        elif match := re.fullmatch(r"/api/slides/([a-z0-9-]+)/photo", path):
            version = parse_qs(urlsplit(self.path).query).get("v", [None])[0]
            photo = self.server.slides.photo(match[1], version, include_hidden=self.server.sessions.active(self.session_token()))
            if photo:
                media_type, data = photo
                return self.content(data, media_type)
            self.send_error(HTTPStatus.NOT_FOUND)
        else:
            return super().send_head()
        return None

    def json_content(self, status, value):
        return self.content(json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def reply_json(self, status, value):
        with self.json_content(status, value) as body:
            self.copyfile(body, self.wfile)

    def save_slide(self, key=None):
        if not self.can_edit():
            return
        multipart = self.headers.get_content_type() == "multipart/form-data"
        limit = MAX_PHOTO_BYTES + 32 * 1024 if multipart else 16 * 1024
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= limit:
                self.reply_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "사진은 10MB까지 저장할 수 있습니다."})
                return
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError("업로드가 완료되지 않았습니다.")
            if multipart:
                settings, photo = read_upload(self.headers["Content-Type"], body)
            else:
                settings, photo = json.loads(body), None
            slide = self.server.slides.save(key, settings, photo)
        except SlideInputError as error:
            self.reply_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except (ValueError, TypeError):
            self.reply_json(HTTPStatus.BAD_REQUEST, {"error": "사진 파일과 항목 설정을 확인해 주세요."})
        except KeyError:
            self.reply_json(HTTPStatus.NOT_FOUND, {"error": "슬라이드를 찾을 수 없습니다."})
        except sqlite3.Error:
            self.reply_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "슬라이드를 저장할 수 없습니다. 서버의 저장 공간을 확인해 주세요."})
        else:
            status = HTTPStatus.CREATED if key is None else HTTPStatus.OK
            self.reply_json(status, {"id": slide["id"], "slide": slide})

    def edit_playback(self):
        match = re.fullmatch(r"/api/admin/slides/([a-z0-9-]+)", urlsplit(self.path).path)
        if not match:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if not self.can_edit():
            return
        try:
            if self.command == "DELETE":
                slides = self.server.slides.delete_slide(match[1])
            else:
                size = int(self.headers.get("Content-Length", "0"))
                if self.headers.get_content_type() != "application/json" or not 0 < size <= 4096:
                    raise SlideInputError("재생 목록 변경 요청을 확인해 주세요.")
                slides = self.server.slides.update_playback(match[1], json.loads(self.rfile.read(size)))
        except SlideOrderConflict as error:
            self.reply_json(HTTPStatus.CONFLICT, {"error": str(error)})
        except SlideInputError as error:
            self.reply_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except ValueError:
            self.reply_json(HTTPStatus.BAD_REQUEST, {"error": "재생 목록 변경 요청을 확인해 주세요."})
        except KeyError:
            self.reply_json(HTTPStatus.NOT_FOUND, {"error": "슬라이드가 이미 삭제되었거나 목록에 없습니다."})
        except sqlite3.Error:
            self.reply_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "재생 목록을 저장할 수 없습니다."})
        else:
            self.reply_json(HTTPStatus.OK, {"slides": slides})

    def do_PATCH(self):
        self.edit_playback()

    def do_DELETE(self):
        self.edit_playback()

    def do_PUT(self):
        match = re.fullmatch(r"/api/slides/([a-z0-9-]+)", urlsplit(self.path).path)
        if match:
            self.save_slide(match[1])
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/login":
            self.login()
            return
        if path == "/logout":
            if self.same_origin():
                self.server.sessions.logout(self.session_token())
                self.redirect_admin("/login", session="")
            return
        if path == "/api/slides":
            self.save_slide()
            return
        if self.path != "/exit" or self.server.kiosk is None:
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        local_address = self.connection.getsockname()[0]
        if self.client_address[0] != local_address or self.headers.get("Origin") != self.server.kiosk_origin:
            self.send_error(HTTPStatus.FORBIDDEN)
            return

        try:
            self.send_response(HTTPStatus.NO_CONTENT)
            self.end_headers()
        finally:
            self.server.kiosk.terminate()


def run_kiosk(command, server):
    with subprocess.Popen(command) as kiosk:
        server.kiosk = kiosk
        worker = Thread(target=server.serve_forever, daemon=True)
        try:
            worker.start()
            print(f"다른 콘솔에서 종료하려면 `kill {kiosk.pid}`를 실행하세요.", flush=True)
            return kiosk.wait()
        except KeyboardInterrupt:
            return 130
        finally:
            if worker.is_alive():
                server.shutdown()
                worker.join()
            if kiosk.poll() is None:
                kiosk.terminate()
                try:
                    kiosk.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    kiosk.kill()
                    kiosk.wait()


def open_clock(url):
    try:
        if webbrowser.open_new_tab(url):
            return
    except (OSError, webbrowser.Error):
        pass
    print(f"브라우저에서 시계 주소를 직접 열어 주세요. {url}", flush=True)


def main():
    project_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="풍경 시계와 사진 관리 서버")
    parser.add_argument("--serve", action="store_true", help="웹 서버만 실행")
    parser.add_argument("--host", help="접속을 받을 주소 (기본 127.0.0.1, 키오스크는 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8000, help="웹 서버 포트 (기본 8000)")
    parser.add_argument("--data-dir", type=Path, default=project_dir / "data", help="사진과 멘트 저장 폴더")
    args = parser.parse_args()
    use_kiosk = (
        not args.serve
        and sys.platform == "linux"
        and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    )
    if use_kiosk:
        cage = shutil.which("cage")
        chromium = shutil.which("chromium") or shutil.which("chromium-browser")
        if not cage or not chromium:
            raise SystemExit("Cage와 Chromium을 설치하세요. sudo apt install cage chromium")
        if os.geteuid() == 0 or not os.environ.get("XDG_RUNTIME_DIR"):
            raise SystemExit("모니터가 연결된 라즈베리파이 콘솔에 일반 사용자로 로그인하세요.")

    public_dir = project_dir / "public"
    if not (public_dir / "index.html").is_file():
        raise SystemExit("start.py와 함께 public 폴더를 복사하세요.")

    handler = partial(ClockRequestHandler, directory=public_dir)
    host = args.host or ("0.0.0.0" if use_kiosk else "127.0.0.1")
    try:
        with ThreadingHTTPServer((host, args.port), handler) as server:
            server.kiosk = None
            server.sessions = AdminSessions()
            server.slides = SlideStore(public_dir, args.data_dir)
            server.review_content = read_bundled_review(public_dir / "review.json")
            sync_stop = Event()
            Thread(target=sync_review, args=(server, sync_stop), daemon=True).start()
            try:
                local_host = "127.0.0.1" if host == "0.0.0.0" else host
                url = f"http://{local_host}:{server.server_port}"
                server.kiosk_origin = url
                print(f"풍경 시계  {url}/", flush=True)
                print(f"사진 관리  {url}/manage.html", flush=True)
                if host == "0.0.0.0":
                    print(f"같은 네트워크에서 사진 관리  http://<서버 IP>:{server.server_port}/manage.html", flush=True)
                if use_kiosk:
                    with TemporaryDirectory(prefix="screen-clock-") as profile:
                        command = [
                            cage, "-s", "--", chromium, "--ozone-platform=wayland", "--kiosk",
                            "--no-first-run", "--no-default-browser-check", f"--user-data-dir={profile}",
                            f"{url}/?kiosk=1",
                        ]
                        return run_kiosk(command, server)
                if not args.serve:
                    Thread(target=open_clock, args=(f"{url}/",), daemon=True).start()
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
                return 0
            finally:
                sync_stop.set()
    except OSError as error:
        raise SystemExit(f"시계를 시작할 수 없습니다. {error}") from None


if __name__ == "__main__":
    raise SystemExit(main())
