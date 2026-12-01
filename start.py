import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
from functools import partial
from http import HTTPStatus
from http.client import HTTPException
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from urllib.parse import urlsplit
from urllib.request import urlopen

from slides import MAX_PHOTO_BYTES, SlideInputError, SlideStore, read_upload


REVIEW_URL = "https://raw.githubusercontent.com/chaejh1009/screen_clock/main/public/review.json"
REVIEW_REFRESH_SECONDS = 600
REVIEW_MAX_BYTES = 32 * 1024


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
    def content(self, data, media_type, status=HTTPStatus.OK, cache="no-store"):
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        return BytesIO(data)

    def send_head(self):
        path = urlsplit(self.path).path
        if path == "/review.json":
            data = self.server.review_content
            if data is not None:
                return self.content(data, "application/json; charset=utf-8")
            self.send_error(HTTPStatus.SERVICE_UNAVAILABLE)
        elif path == "/api/slides":
            try:
                data = json.dumps(self.server.slides.list_slides(), ensure_ascii=False).encode()
            except sqlite3.Error:
                self.send_error(HTTPStatus.SERVICE_UNAVAILABLE)
                return None
            return self.content(data, "application/json; charset=utf-8")
        elif match := re.fullmatch(r"/api/slides/([0-9a-f]{32})/photo", path):
            photo = self.server.slides.photo(match[1])
            if photo:
                media_type, data = photo
                return self.content(data, media_type, cache="private, max-age=31536000, immutable")
            self.send_error(HTTPStatus.NOT_FOUND)
        else:
            return super().send_head()
        return None

    def reply_json(self, status, value):
        with self.content(json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8", status) as body:
            self.copyfile(body, self.wfile)

    def save_slide(self, key=None):
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{self.headers.get('Host')}":
            self.reply_json(HTTPStatus.FORBIDDEN, {"error": "시계를 연 주소에서 저장해 주세요."})
            return
        limit = MAX_PHOTO_BYTES + 32 * 1024 if key is None else 16 * 1024
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= limit:
                self.reply_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "사진은 10MB까지 저장할 수 있습니다."})
                return
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError("업로드가 완료되지 않았습니다.")
            if key is None:
                key = self.server.slides.add(read_upload(self.headers.get("Content-Type", ""), body))
                status = HTTPStatus.CREATED
            else:
                self.server.slides.update(key, json.loads(body))
                status = HTTPStatus.OK
        except SlideInputError as error:
            self.reply_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except (ValueError, TypeError):
            self.reply_json(HTTPStatus.BAD_REQUEST, {"error": "사진 형식, 멘트 길이와 시계 위치를 확인해 주세요."})
        except KeyError:
            self.reply_json(HTTPStatus.NOT_FOUND, {"error": "사진을 찾을 수 없습니다."})
        except sqlite3.Error:
            self.reply_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "사진을 저장할 수 없습니다. 서버의 저장 공간을 확인해 주세요."})
        else:
            self.reply_json(status, {"id": key})

    def do_PUT(self):
        match = re.fullmatch(r"/api/slides/([a-z0-9-]+)", urlsplit(self.path).path)
        if match:
            self.save_slide(match[1])
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self):
        if urlsplit(self.path).path == "/api/slides":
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


def main():
    project_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="풍경 시계와 사진 관리 서버")
    parser.add_argument("--serve", action="store_true", help="키오스크 없이 웹 서버만 실행")
    parser.add_argument("--host", help="접속을 받을 주소 (기본 0.0.0.0, --serve에서는 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="웹 서버 포트 (기본 8000)")
    parser.add_argument("--data-dir", type=Path, default=project_dir / "data", help="사진과 멘트 저장 폴더")
    args = parser.parse_args()
    if not args.serve:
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
    host = args.host or ("127.0.0.1" if args.serve else "0.0.0.0")
    try:
        with ThreadingHTTPServer((host, args.port), handler) as server:
            server.kiosk = None
            server.slides = SlideStore(public_dir, args.data_dir)
            server.review_content = read_bundled_review(public_dir / "review.json")
            sync_stop = Event()
            Thread(target=sync_review, args=(server, sync_stop), daemon=True).start()
            try:
                local_host = "127.0.0.1" if host == "0.0.0.0" else host
                url = f"http://{local_host}:{server.server_port}"
                server.kiosk_origin = url
                print(f"사진 관리  {url}/manage.html", flush=True)
                if host == "0.0.0.0":
                    print(f"같은 네트워크에서 사진 관리  http://<서버 IP>:{server.server_port}/manage.html", flush=True)
                if args.serve:
                    try:
                        server.serve_forever()
                    except KeyboardInterrupt:
                        pass
                    return 0
                with TemporaryDirectory(prefix="screen-clock-") as profile:
                    command = [
                        cage, "-s", "--", chromium, "--ozone-platform=wayland", "--kiosk",
                        "--no-first-run", "--no-default-browser-check", f"--user-data-dir={profile}",
                        f"{url}/?kiosk=1",
                    ]
                    return run_kiosk(command, server)
            finally:
                sync_stop.set()
    except OSError as error:
        raise SystemExit(f"시계를 시작할 수 없습니다. {error}") from None


if __name__ == "__main__":
    raise SystemExit(main())
