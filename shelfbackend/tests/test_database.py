"""Migration of the filament database"""
import logging
import os
import sqlite3
import tempfile
import unittest

from app_backend import Filament, db, migrate_database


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
        # New filaments can be added without the dropped columns
        Filament.create(uid="04 BB", filament_description="", color_name="", color_code="ff0000ff",
                        type_code="GFL99", maker="", weight=0)
        self.assertEqual(Filament.select().count(), 2)

    def test_old_tag_format_dropped(self):
        # The filament table while tags in the old format were marked
        con = sqlite3.connect(self.path)
        con.execute("""CREATE TABLE "filament" ("id" INTEGER NOT NULL PRIMARY KEY, "uid" VARCHAR(255) NOT NULL,
            "filament_description" VARCHAR(255) NOT NULL, "color_name" VARCHAR(255) NOT NULL,
            "color_code" VARCHAR(255) NOT NULL, "type_code" VARCHAR(255) NOT NULL, "maker" VARCHAR(255) NOT NULL,
            "weight" INTEGER NOT NULL, "empty_spool_weight" INTEGER, "initial_weight" INTEGER, "weighed_at" DATETIME,
            "old_tag_format" INTEGER NOT NULL, "created_at" DATETIME NOT NULL, "updated_at" DATETIME NOT NULL)""")
        con.execute("""INSERT INTO filament VALUES (1, '04 AA', 'eSun PETG', 'Grey', '949494ff', 'GFG99', 'eSun',
            700, 250, 1000, NULL, 0, '2026-01-01', '2026-01-01')""")
        con.commit()
        con.close()

        db.init(self.path)
        migrate_database()
        self.assertNotIn("old_tag_format", [c.name for c in db.get_columns("filament")])
        self.assertEqual(Filament.get(Filament.uid == "04 AA").weight, 700)
        Filament.create(uid="04 BB", filament_description="", color_name="", color_code="ff0000ff",
                        type_code="GFL99", maker="", weight=0)

    def test_new_database(self):
        db.init(self.path)
        migrate_database()
        self.assertNotIn("owner", [c.name for c in db.get_columns("filament")])


if __name__ == "__main__":
    unittest.main()
