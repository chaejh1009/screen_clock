import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from slides import SlideInputError, SlideStore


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


if __name__ == "__main__":
    unittest.main()
