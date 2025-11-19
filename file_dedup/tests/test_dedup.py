import os
import sqlite3
import tempfile
import shutil
import unittest
from PIL import Image

import dedup_images as di


def create_image(path: str, color=(255, 0, 0), size=(64, 64)):
    img = Image.new("RGB", size, color)
    img.save(path)


class TestDedup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "test.db")
        self.conn = di.connect_db(self.db)
        di.ensure_schema(self.conn)

    def tearDown(self):
        try:
            self.conn.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_dedupe_moves_duplicate(self):
        root = os.path.join(self.tmp, "images")
        os.makedirs(root, exist_ok=True)
        a = os.path.join(root, "a.png")
        b = os.path.join(root, "b.png")
        create_image(a, (10, 10, 10))
        shutil.copyfile(a, b)
        ds = "ds1"
        inserted, moved, details = di.dedupe_dataset(self.conn, ds, root, threshold=0, hash_size=8)
        self.assertEqual(inserted, 1)
        self.assertEqual(moved, 1)
        dup_root = root + "_重复"
        self.assertTrue(os.path.exists(os.path.join(dup_root, "b.png")))

    def test_preserve_structure(self):
        root = os.path.join(self.tmp, "images2")
        sub = os.path.join(root, "sub")
        os.makedirs(sub, exist_ok=True)
        a = os.path.join(sub, "a.jpg")
        b = os.path.join(sub, "b.jpg")
        create_image(a, (100, 100, 100))
        shutil.copyfile(a, b)
        ds = "ds2"
        inserted, moved, details = di.dedupe_dataset(self.conn, ds, root, threshold=0, hash_size=8)
        self.assertEqual(inserted, 1)
        self.assertEqual(moved, 1)
        dup_root = root + "_重复"
        self.assertTrue(os.path.exists(os.path.join(dup_root, "sub", "b.jpg")))

    def test_delete_dataset(self):
        root = os.path.join(self.tmp, "images3")
        os.makedirs(root, exist_ok=True)
        a = os.path.join(root, "a.png")
        b = os.path.join(root, "b.png")
        create_image(a, (1, 2, 3))
        create_image(b, (4, 5, 6))
        ds = "ds3"
        di.dedupe_dataset(self.conn, ds, root, threshold=0, hash_size=8)
        did = di.get_or_create_dataset(self.conn, ds)
        before_cnt = len(di.fetch_existing_hashes(self.conn, did))
        ok, cnt = di.delete_dataset(self.conn, ds)
        self.assertTrue(ok)
        self.assertEqual(cnt, before_cnt)
        cur = self.conn.execute("SELECT id FROM datasets WHERE name = ?", (ds,))
        self.assertIsNone(cur.fetchone())

    def test_zero_size_moves_to_bad(self):
        root = os.path.join(self.tmp, "images_bad")
        os.makedirs(root, exist_ok=True)
        bad = os.path.join(root, "bad.jpeg")
        # create zero-byte file
        with open(bad, "wb") as f:
            pass
        ds = "ds_bad"
        inserted, moved, details = di.dedupe_dataset(self.conn, ds, root, threshold=0, hash_size=8)
        self.assertEqual(inserted, 0)
        self.assertEqual(moved, 0)
        bad_root = root + "_损坏"
        self.assertTrue(os.path.exists(os.path.join(bad_root, "bad.jpeg")))
        # report exists
        import glob
        matches = glob.glob(os.path.join(bad_root, "损坏报告_*.txt"))
        self.assertTrue(len(matches) > 0)


if __name__ == "__main__":
    unittest.main()