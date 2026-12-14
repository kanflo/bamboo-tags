"""Migration of the filament database"""
import logging
import os
import sqlite3
import tempfile
import unittest

from app_backend import Filament, db, migrate_database
from datatypes.tag import Tag
from tests.helpers import make_backend

OLD = "v1/Me/0001/eSun/GFG99/Grey/949494ff/0/0"
NEW = "v1/t=GFG99/c=949494ff/m=eSun/cn=Grey"


class TestMigration(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.INFO)
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "filaments.db")

    def tearDown(self):
        if not db.is_closed():
            db.close()
        self.dir.cleanup()
        logging.disable(logging.NOTSET)

    def test_owner_and_roll_id_dropped(self):
        # The filament table before the owner and roll id were dropped
        con = sqlite3.connect(self.path)
        con.execute("""CREATE TABLE "filament" ("id" INTEGER NOT NULL PRIMARY KEY, "uid" VARCHAR(255) NOT NULL,
            "filament_description" VARCHAR(255) NOT NULL, "color_name" VARCHAR(255) NOT NULL,
            "color_code" VARCHAR(255) NOT NULL, "type_code" VARCHAR(255) NOT NULL, "maker" VARCHAR(255) NOT NULL,
            "owner" VARCHAR(255) NOT NULL, "owner_serial" VARCHAR(255) NOT NULL, "weight" INTEGER NOT NULL,
            "empty_spool_weight" INTEGER, "initial_weight" INTEGER, "weighed_at" DATETIME,
            "created_at" DATETIME NOT NULL, "updated_at" DATETIME NOT NULL)""")
        con.execute("""INSERT INTO filament VALUES (1, '04 AA', 'eSun PETG', 'Grey', '949494ff', 'GFG99', 'eSun',
            'Me', '0001', 700, 250, 1000, NULL, '2026-01-01', '2026-01-01')""")
        con.commit()
        con.close()

        db.init(self.path)
        migrate_database()
        columns = [c.name for c in db.get_columns("filament")]
        self.assertNotIn("owner", columns)
        self.assertNotIn("owner_serial", columns)
        filament = Filament.get(Filament.uid == "04 AA")
        self.assertEqual((filament.maker, filament.weight, filament.initial_weight), ("eSun", 700, 1000))
        # Read before the new format, so in the old one
        self.assertTrue(filament.old_tag_format)
        # New filaments can be added without the dropped columns
        Filament.create(uid="04 BB", filament_description="", color_name="", color_code="ff0000ff",
                        type_code="GFL99", maker="", weight=0)
        self.assertEqual(Filament.select().count(), 2)

    def test_new_database(self):
        db.init(self.path)
        migrate_database()
        self.assertNotIn("owner", [c.name for c in db.get_columns("filament")])


class TestOldTagFormat(unittest.TestCase):
    """Which tags are still in the old format. TODO: Remove with the old format."""
    def setUp(self):
        logging.disable(logging.INFO)
        self.dir = tempfile.TemporaryDirectory()
        db.init(os.path.join(self.dir.name, "filaments.db"))
        migrate_database()
        self.backend = make_backend()

    def tearDown(self):
        if not db.is_closed():
            db.close()
        self.dir.cleanup()
        logging.disable(logging.NOTSET)

    def old_format(self) -> bool:
        return Filament.get(Filament.uid == "04 AA").old_tag_format

    def test_follows_the_tag_read(self):
        self.backend.add_tag_to_db(Tag("04 AA", OLD))
        self.assertTrue(self.old_format())
        self.backend.add_tag_to_db(Tag("04 AA", NEW))
        self.assertFalse(self.old_format())

    def test_new_tag(self):
        self.backend.add_tag_to_db(Tag("04 AA", NEW))
        self.assertFalse(self.old_format())

    def test_rewritten(self):
        self.backend.add_tag_to_db(Tag("04 AA", OLD))
        self.backend.rewrite_old_tag(1, Tag("04 AA", OLD)).join()
        self.assertEqual(self.backend.reader.written[0][2], "04 AA")
        self.assertFalse(self.old_format())

    def test_not_rewritten(self):
        self.backend.reader.ok = False
        self.backend.add_tag_to_db(Tag("04 AA", OLD))
        self.backend.rewrite_old_tag(1, Tag("04 AA", OLD)).join()
        self.assertTrue(self.old_format())


if __name__ == "__main__":
    unittest.main()
