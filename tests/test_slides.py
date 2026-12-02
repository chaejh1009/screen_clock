import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from slides import SlideInputError, SlideOrderConflict, SlideStore


class SlideStoreTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.public = Path(__file__).resolve().parents[1] / "public"
        self.store = SlideStore(self.public, self.data)

    def test_concurrent_retries_keep_one_photo_and_persist_edits(self):
        image = (self.public / "photos" / "jeju.webp").read_bytes()
        key = "a" * 32
        upload = (key, "제주", "image/webp", image, "첫 멘트", 0, 100)
        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(list(workers.map(self.store.add, [upload, upload])), [key, key])
        with self.assertRaises(SlideInputError):
            self.store.add((key, "다른 사진", "image/webp", b"different", "", 50, 50))
        self.store.update(key, {"caption": "다음 멘트", "clock": {"x": 85, "y": 20}})
        reopened = SlideStore(self.public, self.data)
        saved = [slide for slide in reopened.list_slides() if slide.get("uploaded")]
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["caption"], "다음 멘트")
        self.assertEqual(saved[0]["clock"], {"x": 85, "y": 20})
        self.assertEqual(reopened.photo(key), ("image/webp", image))

    def test_reset_restores_the_posters_default_position_and_order(self):
        key = "campus-hours-dec-11"
        original = self.store.list_slides()
        self.store.update(key, {"caption": "운영 안내", "clock": {"x": 10, "y": 0}})
        self.store.update(key, {"caption": "", "clock": None})
        slides = self.store.list_slides()
        self.assertEqual([slide["id"] for slide in slides], [slide["id"] for slide in original])
        poster = next(slide for slide in slides if slide["id"] == key)
        self.assertIsNone(poster["clock"])
        self.assertEqual(poster["defaultClock"], {"x": 100, "y": 100})

    def test_each_item_combination_survives_reopen_with_independent_positions(self):
        key = "moraine-lake"
        photo = next(s for s in self.store.list_slides() if s["id"] == key)["items"][0]
        caption = {"type": "caption", "text": "수업 안내", "position": {"x": 0, "y": 80}}
        clock = {"type": "clock", "place": "Moraine Lake", "position": {"x": 95, "y": 5}}
        for count in range(4):
            for subset in combinations([photo, caption, clock], count):
                with self.subTest(types=[item["type"] for item in subset]):
                    self.store.save(key, {"items": list(reversed(subset))})
                    reopened = SlideStore(self.public, self.data).list_slides()
                    self.assertEqual(next(s["items"] for s in reopened if s["id"] == key), list(subset))

    def test_create_without_photo_and_reject_incomplete_edits_atomically(self):
        self.assertEqual(self.store.save(None, {"items": [{"type": "clock"}]})["name"], "시계")
        caption = {"type": "caption", "text": "공지"}
        saved = self.store.save(None, {"items": [caption]})
        self.assertEqual((saved["name"], saved["items"]), ("공지", [caption]))
        with self.assertRaises(SlideInputError):
            self.store.save(None, {"items": []})
        for bad in ([caption, caption], [{"type": "missing"}], [{"type": "photo"}],
                    [{"type": "photo", "src": "photos/jeju.webp"}], [{"type": "caption", "text": " "}],
                    [{**caption, "position": {"x": 0, "y": 101}}], [{"type": "clock", "position": {"x": True, "y": 0}}],
                    [{"type": "clock", "label": 42}], [{"type": "clock", "label": "글" * 241}]):
            with self.subTest(items=bad), self.assertRaises(SlideInputError):
                self.store.save(saved["id"], {"items": bad})
        self.assertEqual(self.store.list_slides()[-1]["items"], [caption])

    def test_clock_label_can_override_and_clear_a_place_independently_of_white_caption(self):
        key = "moraine-lake"
        photo, caption, clock = next(s["items"] for s in self.store.list_slides() if s["id"] == key)
        self.assertEqual(clock["place"], "Moraine Lake")
        caption = {**caption, "position": {"x": 75, "y": 80}}
        point = {"x": 10, "y": 15}
        clock = {"type": "clock", "label": "  AI Demo 진행 중  ", "position": point}
        saved = self.store.save(key, {"items": [photo, caption, clock]})
        self.assertEqual(saved["items"][1], caption)
        self.assertEqual(saved["items"][2], {"type": "clock", "place": "AI Demo 진행 중",
                                             "label": "AI Demo 진행 중", "position": point})
        self.assertEqual(saved["place"], "AI Demo 진행 중")

        # Earlier editors only sent coordinates when saving the clock.
        saved = self.store.save(key, {"items": [photo, {"type": "clock", "position": point}]})
        self.assertEqual([i["type"] for i in saved["items"]], ["photo", "clock"])
        self.assertEqual(saved["items"][-1]["label"], "AI Demo 진행 중")
        self.store.save(key, {"items": [photo, caption, {**clock, "label": " "}]})
        reopened = SlideStore(self.public, self.data)
        saved = next(s for s in reopened.list_slides() if s["id"] == key)
        self.assertEqual(saved["items"][1], caption)
        self.assertEqual(saved["items"][2]["label"], "")
        self.assertEqual(saved["items"][2]["position"], point)
        self.assertNotIn("place", saved)
        saved = reopened.save(key, {"caption": "새 흰색 멘트", "clock": point})
        self.assertEqual(saved["items"][-1]["label"], "")
        self.assertEqual(saved["caption"], "새 흰색 멘트")

    def test_new_clock_only_slide_uses_its_own_label(self):
        saved = self.store.save(None, {"items": [{"type": "clock", "label": "오후 수업"}]})
        self.assertEqual(saved["name"], "오후 수업")
        self.assertEqual(saved["items"], [{"type": "clock", "label": "오후 수업", "place": "오후 수업"}])
        self.assertEqual(saved["caption"], "")
        caption = {"type": "caption", "text": "회의실로 오세요"}
        saved = self.store.save(saved["id"], {"items": [caption]})
        self.assertEqual(saved["items"], [caption])
        self.assertNotIn("place", saved)

    def test_sizes_persist_independently_across_edits_and_older_clients(self):
        caption = {"type": "caption", "text": "발표 안내", "size": 160, "position": {"x": 10, "y": 80}}
        clock = {"type": "clock", "label": "오후 수업", "size": 75, "labelSize": 135, "position": {"x": 50, "y": 0}}
        key = self.store.save(None, {"items": [caption, clock]})["id"]
        store = SlideStore(self.public, self.data)
        saved = next(s for s in store.list_slides() if s["id"] == key)
        text, time = saved["items"]
        self.assertEqual(text, caption)
        self.assertEqual(time, {**clock, "place": clock["label"]})
        # Earlier editors don't send size fields.
        saved = store.save(key, {"caption": "다음 수업", "clock": clock["position"]})
        text, time = saved["items"]
        self.assertEqual((text["size"], time["size"], time["labelSize"]), (160, 75, 135))
        saved = store.save(key, {"items": [{**text, "size": 100}, {**time, "labelSize": 50}]})
        text, time = saved["items"]
        self.assertEqual((text["size"], time["size"], time["labelSize"]), (100, 75, 50))
        self.assertEqual(time["position"], clock["position"])

    def test_out_of_range_sizes_leave_the_last_saved_slide_intact(self):
        key = "campus-hours-dec-11"
        clock = {"type": "clock", "size": 200, "labelSize": 50}
        caption = {"type": "caption", "text": "운영 안내", "size": 125}
        saved = self.store.save(key, {"items": [caption, clock]})
        for field, index in (("size", 0), ("size", 1), ("labelSize", 1)):
            for invalid in (49, 201, True, 110.5, "150", None):
                items = [dict(caption), dict(clock)]
                items[index][field] = invalid
                with self.subTest(field=field, index=index, value=invalid), self.assertRaises(SlideInputError):
                    self.store.save(key, {"items": items})
        self.assertEqual(next(s for s in self.store.list_slides() if s["id"] == key), saved)

    def test_legacy_edit_keeps_size_overrides_on_a_sized_bundled_slide(self):
        key = "moraine-lake"
        photo, caption, clock = self.store.builtins[key]["items"]
        caption["size"] = 120
        clock.update(size=90, labelSize=80)
        self.store.save(key, {"items": [photo, {**caption, "size": 150}, {**clock, "size": 140, "labelSize": 75}]})
        saved = self.store.save(key, {"caption": "", "clock": {"x": 25, "y": 60}})
        _, caption, clock = saved["items"]
        self.assertEqual((caption["size"], clock["size"], clock["labelSize"]), (150, 140, 75))

    def test_playlist_order_visibility_and_append_survive_restart(self):
        original = [s["id"] for s in self.store.list_slides()]
        custom = self.store.save(None, {"items": [{"type": "clock"}], "visible": False})["id"]
        self.store.update_playback(custom, {"before": original[1]})
        self.store.update_playback(original[0], {"visible": False})
        self.store.update_playback(original[2], {"before": None})
        expected = [original[0], custom, original[1], *original[3:], original[2]]
        store = SlideStore(self.public, self.data)
        self.assertEqual([s["id"] for s in store.list_slides(include_hidden=True)], expected)
        self.assertEqual([s["id"] for s in store.list_slides()], expected[2:])
        changed = store.save(custom, {"items": [{"type": "caption", "text": "준비 중"}]})
        self.assertFalse(changed["visible"])
        store.update_playback(custom, {"visible": True})
        store.update_playback(original[0], {"visible": True})
        new = store.save(None, {"items": [{"type": "clock"}]})
        self.assertEqual([s["id"] for s in store.list_slides()], expected + [new["id"]])

    def test_name_on_existing_playlist_survives_restart_and_edits_from_older_clients(self):
        directory = self.data / "older-playlist"
        directory.mkdir()
        key = "moraine-lake"
        with closing(sqlite3.connect(directory / "slides.sqlite3")) as db, db:
            db.execute("CREATE TABLE playlist (id TEXT PRIMARY KEY, position INTEGER, visible INTEGER)")
            db.execute("INSERT INTO playlist VALUES (?, 0, 0)", (key,))
        store = SlideStore(self.public, directory)
        original = store.list_slides(include_hidden=True)[0]
        renamed = {**original, "name": "방학 안내"}
        self.assertEqual(store.save(key, {"name": renamed["name"]}), renamed)
        self.assertEqual(store.save(key, {"items": original["items"]}), renamed)
        for invalid in (None, 12, "가" * 121):
            with self.subTest(name=invalid), self.assertRaises(SlideInputError):
                store.save(key, {"name": invalid})
        with self.assertRaises(SlideInputError):
            store.save(key, {"name": "새 이름", "items": [{"type": "caption", "text": ""}]})
        reopened = SlideStore(self.public, directory)
        self.assertEqual(reopened.list_slides(include_hidden=True)[0], renamed)
        self.assertNotIn(key, [s["id"] for s in reopened.list_slides()])
        self.assertEqual(reopened.save(key, {"name": ""}), original)

    def test_delete_bundled_and_uploaded_slides_does_not_revive_ids(self):
        settings = {"uploadId": "f" * 32, "items": [{"type": "photo"}]}
        upload = ("제주", "image/webp", (self.public / "photos/jeju.webp").read_bytes())
        custom = self.store.save(None, settings, upload)["id"]
        builtin = "cohort-welcome"
        self.store.save(builtin, {"items": [{"type": "photo"}]}, upload)
        for key in (custom, builtin):
            self.store.delete_slide(key)
            self.store.delete_slide(key)
        store = SlideStore(self.public, self.data)
        remaining = {s["id"] for s in store.list_slides(include_hidden=True)}
        for key in (custom, builtin):
            self.assertNotIn(key, remaining)
            self.assertIsNone(store.photo(key, include_hidden=True))
            with self.assertRaises(KeyError):
                store.save(key, {"items": [{"type": "clock"}]})
            with self.assertRaises(KeyError):
                store.update_playback(key, {"visible": True})
        with self.assertRaises(KeyError):
            store.save(None, settings, upload)

    def test_relative_moves_and_stale_destinations_are_atomic(self):
        first, second, third, *rest = [s["id"] for s in self.store.list_slides()]
        self.store.delete_slide(second)
        with self.assertRaises(SlideOrderConflict):
            self.store.update_playback(first, {"visible": False, "before": second})
        for invalid in ({"visible": 0}, {"before": []}, {}, {"items": []}):
            with self.assertRaises(SlideInputError):
                self.store.update_playback(first, invalid)
        self.assertEqual(self.store.list_slides()[0]["id"], first)
        with ThreadPoolExecutor(max_workers=2) as workers:
            hide = workers.submit(self.store.update_playback, third, {"visible": False})
            move = workers.submit(self.store.update_playback, third, {"before": first})
            hide.result()
            move.result()
        self.assertEqual([s["id"] for s in self.store.list_slides(include_hidden=True)], [third, first, *rest])
        self.assertEqual([s["id"] for s in self.store.list_slides()], [first, *rest])

    def test_replacing_then_deleting_photo_keeps_text_and_does_not_replay_upload(self):
        caption = {"type": "caption", "text": "알림", "position": {"x": 25, "y": 90}}
        settings = {"uploadId": "b" * 32, "items": [{"type": "photo"}, caption]}
        first = ("제주", "image/webp", (self.public / "photos/jeju.webp").read_bytes())
        second = ("모레인", "image/webp", (self.public / "photos/moraine-lake.webp").read_bytes())
        saved = self.store.save(None, settings, first)
        key = saved["id"]
        version = saved["items"][0]["src"].partition("?v=")[2]
        self.assertEqual(self.store.photo(key, version), first[1:])
        updated = self.store.save(key, {"items": settings["items"]}, second)
        self.assertIsNone(self.store.photo(key, version))
        self.assertEqual(self.store.photo(key, updated["items"][0]["src"].partition("?v=")[2]), second[1:])
        self.store.save(key, {"items": [caption]})
        self.assertEqual(self.store.save(None, settings, first)["items"], [caption])
        self.assertIsNone(self.store.photo(key))

    def test_original_database_migrates_uploaded_photo_and_bundled_captions_once(self):
        path = self.data / "previous"
        path.mkdir()
        key = "c" * 32
        image = (self.public / "photos/jeju.webp").read_bytes()
        with closing(sqlite3.connect(path / "slides.sqlite3")) as db, db:
            db.execute("""CREATE TABLE slides (id TEXT PRIMARY KEY, name TEXT, media_type TEXT,
                       photo BLOB, caption TEXT NOT NULL, x INTEGER, y INTEGER)""")
            db.executemany("INSERT INTO slides VALUES (?, ?, ?, ?, ?, ?, ?)", [
                (key, "옛 사진", "image/webp", image, "이전 멘트", 15, 90),
                ("cohort-welcome", None, None, None, "새 기수입니다.", None, None),
                ("moraine-lake", None, None, None, "", 30, 60)
            ])
        old = SlideStore(self.public, path)
        slides = {s["id"]: s["items"] for s in old.list_slides()}
        self.assertEqual(slides[key], [{"type": "photo", "src": f"/api/slides/{key}/photo"},
                                      {"type": "caption", "text": "이전 멘트"},
                                      {"type": "clock", "position": {"x": 15, "y": 90}}])
        self.assertEqual(old.photo(key), ("image/webp", image))
        self.assertTrue(slides["cohort-welcome"][1]["text"].endswith("\n새 기수입니다."))
        self.assertEqual(slides["moraine-lake"][1]["style"], "location")
        self.assertEqual(slides["moraine-lake"][2]["position"], {"x": 30, "y": 60})
        old.save(key, {"items": []})
        self.assertEqual(SlideStore(self.public, path).list_slides()[-1]["items"], [])


if __name__ == "__main__":
    unittest.main()
