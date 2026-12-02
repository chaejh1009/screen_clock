import json
import re
import sqlite3
from contextlib import closing
from copy import deepcopy
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
from uuid import uuid4


MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_NAME_LENGTH = 120
MAX_CAPTION_LENGTH = 240
MIN_SIZE_PERCENT = 50
MAX_SIZE_PERCENT = 200
ITEM_TYPES = ("photo", "caption", "clock")
REVIEW_STYLES = ("project-review", "blog-review")


class SlideInputError(ValueError):
    """A validation message that can be displayed in the editor."""


class SlideOrderConflict(ValueError):
    """The destination of a move disappeared before it could be applied."""


def checked_position(value):
    if not isinstance(value, dict):
        raise SlideInputError("항목 위치를 확인해 주세요.")
    x, y = value.get("x"), value.get("y")
    if any(type(n) is not int or not 0 <= n <= 100 for n in (x, y)):
        raise SlideInputError("항목 위치는 0~100 사이의 정수로 지정해 주세요.")
    return {"x": x, "y": y}


def checked_size(value):
    if type(value) is not int or not MIN_SIZE_PERCENT <= value <= MAX_SIZE_PERCENT:
        raise SlideInputError(f"크기는 {MIN_SIZE_PERCENT}~{MAX_SIZE_PERCENT}% 사이의 정수로 지정해 주세요.")
    return value


def indexed(items):
    return {item["type"]: item for item in items}


def legacy_items(defaults, caption, clock, src=None):
    """Translate a pre-item slide without losing its bundled announcement or custom text."""
    if not isinstance(caption, str) or len(caption) > MAX_CAPTION_LENGTH:
        raise SlideInputError("멘트는 240자까지 입력할 수 있습니다.")
    items = indexed(deepcopy(defaults))
    if src is not None:
        items["photo"] = {"type": "photo", "src": src}
    if caption.strip():
        native = items.get("caption", {})
        style = native.get("style")
        if style == "welcome":
            native["text"] += "\n" + caption.strip()
        elif style in REVIEW_STYLES:
            native["text"] = caption.strip()
        else:
            items["caption"] = {"type": "caption", "text": caption.strip()}
    time = items.setdefault("clock", {"type": "clock"})
    if clock is not None:
        time["position"] = checked_position(clock)
    return [items[kind] for kind in ITEM_TYPES if kind in items]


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
    name = Path((photo.get_filename() or "").replace("\\", "/")).stem.strip()[:MAX_NAME_LENGTH] or "업로드한 사진"
    return json.loads(fields["settings"].get_payload(decode=True)), (name, media_type, data)


def clean_items(raw, defaults, previous, upload_src):
    if not isinstance(raw, list) or len(raw) > len(ITEM_TYPES):
        raise SlideInputError("사진·멘트·시계 목록을 확인해 주세요.")
    result = {}
    defaults, previous = indexed(defaults), indexed(previous)
    for item in raw:
        kind = item.get("type") if isinstance(item, dict) else None
        if kind not in ITEM_TYPES or kind in result:
            raise SlideInputError("사진, 멘트, 시계는 한 화면에 한 개씩 추가할 수 있습니다.")
        default = defaults.get(kind, {})
        if kind == "photo":
            if upload_src:
                result[kind] = {"type": kind, "src": upload_src}
            else:
                src = item.get("src")
                photo = next((p for p in (previous.get(kind), default) if p and p["src"] == src), None)
                if not photo:
                    raise SlideInputError("사용할 사진 파일을 선택해 주세요.")
                result[kind] = dict(photo)
            continue
        saved_item = previous.get(kind, default)
        if kind == "clock":
            clean = dict(default or {"type": kind})
            if "label" in item or "label" in saved_item:
                label = item.get("label", saved_item.get("label"))
                if not isinstance(label, str) or len(label) > MAX_CAPTION_LENGTH:
                    raise SlideInputError(f"시계 위 주황색 문구는 {MAX_CAPTION_LENGTH}자까지 입력할 수 있습니다.")
                clean["label"] = " ".join(label.splitlines()).strip()
        else:
            style = item.get("style")
            if style is not None and style != default.get("style"):
                raise SlideInputError("멘트 형식을 확인해 주세요.")
            text = item.get("text")
            limit = MAX_CAPTION_LENGTH + (len(default["text"]) + 1 if style == "welcome" else 0)
            if not isinstance(text, str) or len(text) > limit:
                raise SlideInputError(f"멘트는 {limit}자까지 입력할 수 있습니다.")
            if not text.strip() and style not in REVIEW_STYLES:
                raise SlideInputError("멘트를 입력하거나 목록에서 삭제해 주세요.")
            clean = {"type": kind, "text": text.strip()}
            if style:
                clean["style"] = style
        size_fields = ("size", "labelSize") if kind == "clock" else ("size",)
        for field in size_fields:
            if field in item or field in saved_item:
                clean[field] = checked_size(item.get(field, saved_item.get(field)))
        if item.get("position") is not None:
            clean["position"] = checked_position(item["position"])
        result[kind] = clean
    if upload_src and "photo" not in result:
        raise SlideInputError("업로드할 사진 항목을 추가해 주세요.")
    return [result[kind] for kind in ITEM_TYPES if kind in result]


def public_slide(key, name, items, custom, visible=True):
    # Older players read the orange clock heading from "place".
    items = [dict(item, place=item["label"]) if item["type"] == "clock" and "label" in item else item
             for item in items]
    slide = {"id": key, "name": name, "items": items, "uploaded": custom, "visible": bool(visible)}
    # Older open clients still read these fields; the item list is authoritative.
    components = indexed(items)
    photo, caption, clock = (components.get(kind, {}) for kind in ITEM_TYPES)
    slide.update({k: v for k, v in photo.items() if k != "type"})
    style, text = caption.get("style"), caption.get("text", "")
    if style == "welcome":
        slide["caption"] = "\n".join(text.split("\n")[2:])
    else:
        slide["caption"] = "" if style == "location" else text
    slide["clock"] = clock.get("position")
    if style == "location":
        slide["region"] = text.partition("\n")[2]
    if style in REVIEW_STYLES:
        slide["review"] = style
    if clock.get("place"):
        slide["place"] = clock["place"]
    if clock.get("defaultPosition"):
        slide["defaultClock"] = clock["defaultPosition"]
    return slide


class SlideStore:
    def __init__(self, public_dir, data_dir):
        records = json.loads((public_dir / "slides.json").read_text(encoding="utf-8"))
        self.builtins = {slide["id"]: slide for slide in records}
        data_dir.mkdir(parents=True, exist_ok=True)
        self.database = data_dir / "slides.sqlite3"
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS slides (
                    id TEXT PRIMARY KEY, name TEXT, media_type TEXT, photo BLOB,
                    caption TEXT NOT NULL, x INTEGER, y INTEGER, items TEXT, creation_hash TEXT
                )
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(slides)")}
            if "items" not in columns:
                db.execute("ALTER TABLE slides ADD COLUMN items TEXT")
            if "creation_hash" not in columns:
                db.execute("ALTER TABLE slides ADD COLUMN creation_hash TEXT")
            rows = db.execute("SELECT id, name, caption, x, y FROM slides WHERE items IS NULL").fetchall()
            for key, name, caption, x, y in rows:
                defaults = self.builtins.get(key, {}).get("items", [])
                src = f"/api/slides/{key}/photo" if name is not None else None
                items = legacy_items(defaults, caption, {"x": x, "y": y} if x is not None else None, src)
                db.execute("UPDATE slides SET items=? WHERE id=?", (json.dumps(items), key))

            # A NULL position remembers a deleted ID across restarts and retried uploads.
            db.execute("""CREATE TABLE IF NOT EXISTS playlist (
                id TEXT PRIMARY KEY, position INTEGER, visible INTEGER NOT NULL DEFAULT 1 CHECK(visible IN (0, 1)),
                display_name TEXT
            )""")
            if "display_name" not in {row[1] for row in db.execute("PRAGMA table_info(playlist)")}:
                db.execute("ALTER TABLE playlist ADD COLUMN display_name TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS playlist_position ON playlist(position)")
            custom = db.execute("SELECT id FROM slides WHERE name IS NOT NULL ORDER BY rowid").fetchall()
            db.executemany("""
                INSERT OR IGNORE INTO playlist (id, position)
                SELECT ?, COALESCE(MAX(position), -1) + 1 FROM playlist
            """, [(key,) for key in self.builtins] + custom)

    def _list_slides(self, db, include_hidden):
        rows = db.execute("""
            SELECT p.id, s.name, s.items, p.visible, p.display_name
            FROM playlist AS p LEFT JOIN slides AS s ON s.id = p.id
            WHERE p.position IS NOT NULL AND (p.visible = 1 OR ?) ORDER BY p.position, p.id
        """, (include_hidden,))
        result = []
        for key, name, items, visible, display_name in rows:
            builtin = self.builtins.get(key)
            if name is None and builtin is None:
                continue
            title = name if name is not None else builtin["name"]
            contents = json.loads(items) if items is not None else builtin["items"]
            result.append(public_slide(key, display_name or title, contents, name is not None, visible))
        return result

    def list_slides(self, *, include_hidden=False):
        with closing(sqlite3.connect(self.database)) as db:
            return self._list_slides(db, include_hidden)

    def update_playback(self, key, changes):
        if not isinstance(changes, dict) or not changes or changes.keys() - {"before", "visible"}:
            raise SlideInputError("변경할 재생 순서나 노출 여부를 확인해 주세요.")
        if "visible" in changes and type(changes["visible"]) is not bool:
            raise SlideInputError("노출 여부를 체크해 주세요.")
        before = changes.get("before")
        if before is not None and not isinstance(before, str):
            raise SlideInputError("이동할 위치를 확인해 주세요.")
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM playlist WHERE id=? AND position IS NOT NULL", (key,)).fetchone():
                raise KeyError(key)
            if "before" in changes and before != key:
                order = [row[0] for row in db.execute("SELECT id FROM playlist WHERE position IS NOT NULL ORDER BY position, id")]
                order.remove(key)
                if before is not None and before not in order:
                    raise SlideOrderConflict("이동할 위치의 슬라이드가 삭제되었습니다. 새 목록에서 다시 옮겨 주세요.")
                order.insert(order.index(before) if before is not None else len(order), key)
                db.executemany("UPDATE playlist SET position=? WHERE id=?", enumerate(order))
            if "visible" in changes:
                db.execute("UPDATE playlist SET visible=? WHERE id=?", (changes["visible"], key))
            return self._list_slides(db, True)

    def delete_slide(self, key):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("UPDATE playlist SET position=NULL, visible=0 WHERE id=?", (key,)).rowcount:
                raise KeyError(key)
            db.execute("DELETE FROM slides WHERE id=?", (key,))
            return self._list_slides(db, True)

    def save(self, key, settings, upload=None):
        if not isinstance(settings, dict):
            raise SlideInputError("표시할 항목 목록을 확인해 주세요.")
        requested_name = settings.get("name", "")
        if not isinstance(requested_name, str) or len(requested_name) > MAX_NAME_LENGTH:
            raise SlideInputError(f"슬라이드 이름은 {MAX_NAME_LENGTH}자까지 입력할 수 있습니다.")
        requested_name = " ".join(requested_name.splitlines()).strip() or None
        creating = key is None
        if creating:
            key = settings.get("uploadId", uuid4().hex)
            if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{32}", key) or key in self.builtins:
                raise SlideInputError("새 슬라이드를 다시 선택해 주세요.")
            if type(settings.get("visible", True)) is not bool:
                raise SlideInputError("노출 여부를 체크해 주세요.")
        builtin = self.builtins.get(key)
        defaults = builtin["items"] if builtin else []
        digest = sha256(upload[2]).hexdigest() if upload else None
        upload_src = f"/api/slides/{key}/photo?v={digest}" if upload else None
        fingerprint = json.dumps([settings, upload[0] if upload else None, digest], sort_keys=True)
        fingerprint = sha256(fingerprint.encode()).hexdigest()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            entry = db.execute("SELECT position, visible, display_name FROM playlist WHERE id=?", (key,)).fetchone()
            if (entry and entry[0] is None) or (not creating and not entry):
                raise KeyError(key)
            visible = bool(entry[1]) if entry else settings.get("visible", True)
            display_name = entry[2] if entry else None
            row = db.execute("SELECT name, items, creation_hash FROM slides WHERE id=?", (key,)).fetchone()
            if creating and row:
                same = row[2] == fingerprint
                if row[2] is None and upload:
                    same = db.execute("SELECT 1 FROM slides WHERE id=? AND name=? AND photo=?",
                                      (key, upload[0], upload[2])).fetchone() is not None
                if not same:
                    raise SlideInputError("다른 슬라이드와 겹쳤습니다. 새 슬라이드를 다시 선택해 주세요.")
                return public_slide(key, display_name or row[0], json.loads(row[1]), True, visible)
            if not creating and not (builtin or row):
                raise KeyError(key)
            previous = json.loads(row[1]) if row else defaults
            name = builtin["name"] if builtin else (row[0] if row else None)
            if "name" in settings:
                display_name = requested_name
                if not creating:
                    db.execute("UPDATE playlist SET display_name=? WHERE id=?", (display_name, key))
                    if settings.keys() == {"name"} and upload is None:
                        return public_slide(key, display_name or name, previous, not builtin, visible)
            if "items" in settings:
                raw = settings["items"]
            else:
                if creating and not upload:
                    raise SlideInputError("새 슬라이드에 표시할 항목을 추가해 주세요.")
                if not creating and not {"caption", "clock"} <= settings.keys():
                    raise SlideInputError("멘트와 시계 위치를 함께 보내 주세요.")
                current_photo = indexed(previous).get("photo", {})
                clock = settings.get("clock", {"x": 50, "y": 50})
                raw = legacy_items(defaults, settings.get("caption", ""), clock, upload_src or current_photo.get("src"))
                # Older forms only submitted text and coordinates, even on a slide with bundled sizes.
                for part in raw:
                    part.pop("size", None)
                    part.pop("labelSize", None)
            items = clean_items(raw, defaults, previous, upload_src)
            if creating and not items:
                raise SlideInputError("새 슬라이드에 표시할 항목을 추가해 주세요.")
            parts = indexed(items)
            if not name:
                first_line = parts.get("caption", {}).get("text", "").partition("\n")[0]
                heading = parts.get("clock", {}).get("label", "")
                name = upload[0] if upload else (first_line or heading or "시계")[:48]
            if creating:
                db.execute("""INSERT INTO playlist (id, position, visible, display_name)
                              SELECT ?, COALESCE(MAX(position), -1) + 1, ?, ? FROM playlist""",
                           (key, visible, display_name))
            db.execute("""
                INSERT INTO slides (id, name, caption, items, creation_hash) VALUES (?, ?, '', ?, ?)
                ON CONFLICT(id) DO UPDATE SET items=excluded.items, caption='', x=NULL, y=NULL
            """, (key, None if builtin else name, json.dumps(items, ensure_ascii=False), fingerprint if creating else None))
            if upload:
                db.execute("UPDATE slides SET media_type=?, photo=? WHERE id=?", (upload[1], upload[2], key))
            elif not parts.get("photo", {}).get("src", "").startswith("/api/slides/"):
                db.execute("UPDATE slides SET media_type=NULL, photo=NULL WHERE id=? AND photo IS NOT NULL", (key,))
        return public_slide(key, display_name or name, items, not builtin, visible)

    def add(self, upload):
        key, name, mime, data, caption, x, y = upload
        return self.save(None, {"uploadId": key, "caption": caption, "clock": {"x": x, "y": y}},
                         (name, mime, data))["id"]

    def update(self, key, settings):
        return self.save(key, settings)

    def photo(self, key, version=None, *, include_hidden=False):
        with closing(sqlite3.connect(self.database)) as db:
            row = db.execute("""
                SELECT s.media_type, s.photo, s.items FROM slides AS s JOIN playlist AS p ON p.id=s.id
                WHERE s.id=? AND s.photo IS NOT NULL AND p.position IS NOT NULL AND (p.visible=1 OR ?)
            """, (key, include_hidden)).fetchone()
        if row and version is not None:
            source = indexed(json.loads(row[2])).get("photo", {}).get("src")
            if source != f"/api/slides/{key}/photo?v={version}":
                return None
        return row[:2] if row else None
