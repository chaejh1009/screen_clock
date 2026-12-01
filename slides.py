import json
import re
import sqlite3
from contextlib import closing
from email import policy
from email.parser import BytesParser
from pathlib import Path
from uuid import uuid4


MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_CAPTION_LENGTH = 240


class SlideInputError(ValueError):
    """A validation message that can be displayed in the editor."""


def slide_settings(caption, clock):
    if not isinstance(caption, str) or len(caption) > MAX_CAPTION_LENGTH:
        raise SlideInputError("멘트는 240자까지 입력할 수 있습니다.")
    if clock is None:
        return caption.strip(), None, None
    if not isinstance(clock, dict):
        raise SlideInputError("시계 위치를 확인해 주세요.")
    x, y = clock.get("x"), clock.get("y")
    if any(type(value) is not int or not 0 <= value <= 100 for value in (x, y)):
        raise SlideInputError("시계 위치는 0~100 사이의 정수로 지정해 주세요.")
    return caption.strip(), x, y


def read_upload(content_type, body):
    header = b"Content-Type: " + content_type.encode("latin-1") + b"\r\n\r\n"
    form = BytesParser(policy=policy.default).parsebytes(header + body)
    if form.get_content_type() != "multipart/form-data" or not form.is_multipart() or form.defects:
        raise SlideInputError("사진 업로드 형식을 확인해 주세요.")
    fields = {part.get_param("name", header="content-disposition"): part for part in form.iter_parts()}
    if "photo" not in fields or "settings" not in fields:
        raise SlideInputError("사진과 표시 설정을 함께 보내 주세요.")
    photo = fields["photo"]
    data = photo.get_payload(decode=True)
    if not data or len(data) > MAX_PHOTO_BYTES:
        raise SlideInputError("10MB 이하의 사진을 선택해 주세요.")
    if data.startswith(b"\xff\xd8\xff") and data.find(b"\xff\xd9", 3) != -1:
        media_type = "image/jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") and data.find(b"IEND", 33) != -1:
        media_type = "image/png"
    elif (data[:4] == b"RIFF" and data[8:12] == b"WEBP"
          and data[12:16] in (b"VP8 ", b"VP8L", b"VP8X") and 20 < int.from_bytes(data[4:8], "little") + 8 <= len(data)):
        media_type = "image/webp"
    else:
        raise SlideInputError("열 수 있는 JPG, PNG, WebP 사진을 선택해 주세요.")
    settings = json.loads(fields["settings"].get_payload(decode=True))
    if not isinstance(settings, dict):
        raise SlideInputError("표시 설정을 확인해 주세요.")
    caption, x, y = slide_settings(settings.get("caption", ""), settings.get("clock", {"x": 50, "y": 50}))
    if x is None:
        raise SlideInputError("시계 위치를 지정해 주세요.")
    key = settings.get("uploadId", uuid4().hex)
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{32}", key):
        raise SlideInputError("사진을 다시 선택해 주세요.")
    name = Path((photo.get_filename() or "").replace("\\", "/")).stem.strip()[:120] or "업로드한 사진"
    return key, name, media_type, data, caption, x, y


class SlideStore:
    def __init__(self, public_dir, data_dir):
        self.builtins = json.loads((public_dir / "slides.json").read_text(encoding="utf-8"))
        self.builtin_ids = {slide["id"] for slide in self.builtins}
        data_dir.mkdir(parents=True, exist_ok=True)
        self.database = data_dir / "slides.sqlite3"
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS slides (
                    id TEXT PRIMARY KEY, name TEXT, media_type TEXT, photo BLOB,
                    caption TEXT NOT NULL, x INTEGER, y INTEGER
                )
            """)

    def list_slides(self):
        slides = {slide["id"]: dict(slide) for slide in self.builtins}
        with closing(sqlite3.connect(self.database)) as db:
            rows = db.execute("SELECT id, name, caption, x, y FROM slides ORDER BY rowid")
            for key, name, caption, x, y in rows:
                if name is not None:
                    slides[key] = {"id": key, "name": name, "src": f"/api/slides/{key}/photo", "uploaded": True}
                if key in slides:
                    slides[key].update(caption=caption, clock={"x": x, "y": y} if x is not None else None)
        return list(slides.values())

    def add(self, upload):
        with closing(sqlite3.connect(self.database)) as db, db:
            result = db.execute("""
                INSERT INTO slides (id, name, media_type, photo, caption, x, y) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET caption=excluded.caption, x=excluded.x, y=excluded.y
                WHERE slides.photo=excluded.photo AND slides.name=excluded.name
            """, upload)
            if not result.rowcount:
                raise SlideInputError("다른 업로드와 겹쳤습니다. 사진을 다시 선택해 주세요.")
        return upload[0]

    def update(self, key, settings):
        if not isinstance(settings, dict) or "caption" not in settings or "clock" not in settings:
            raise SlideInputError("멘트와 시계 위치를 함께 보내 주세요.")
        caption, x, y = slide_settings(settings["caption"], settings["clock"])
        with closing(sqlite3.connect(self.database)) as db, db:
            if key in self.builtin_ids:
                db.execute("""
                    INSERT INTO slides (id, caption, x, y) VALUES (?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET caption=excluded.caption, x=excluded.x, y=excluded.y
                """, (key, caption, x, y))
            else:
                if x is None:
                    raise SlideInputError("시계 위치를 지정해 주세요.")
                result = db.execute("UPDATE slides SET caption=?, x=?, y=? WHERE id=?", (caption, x, y, key))
                if not result.rowcount:
                    raise KeyError(key)

    def photo(self, key):
        with closing(sqlite3.connect(self.database)) as db:
            return db.execute("SELECT media_type, photo FROM slides WHERE id=? AND photo IS NOT NULL",
                              (key,)).fetchone()
