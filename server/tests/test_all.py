"""Smoke tests. Run: python server/tests/test_all.py"""

import json
import os
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(TESTS_DIR)
ROOT = os.path.dirname(SERVER_DIR)
sys.path.insert(0, SERVER_DIR)

DATA_PATH = os.path.join(ROOT, "docs", "data", "anointments.json")
VERSION_PATH = os.path.join(ROOT, "docs", "data", "version.json")

_TMP = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = os.path.join(_TMP.name, "test.db")
# The published site data is also the API container's seed.
os.environ["SEED_PATH"] = DATA_PATH
os.environ["DISABLE_REFRESH"] = "1"

import app  # noqa: E402
import db  # noqa: E402
import scraper  # noqa: E402

FIXTURE = open(os.path.join(TESTS_DIR, "fixture_page.html"), encoding="utf-8").read()


class ParserTest(unittest.TestCase):
    def setUp(self):
        self.records = scraper.parse(FIXTURE, min_records=1)

    def test_only_anointment_rows_are_kept(self):
        # 6 anointment rows; the header rows and the unrelated table are skipped.
        self.assertEqual(len(self.records), 6)
        self.assertNotIn("Not an anointment", [r["notable"] for r in self.records])

    def test_categories_come_from_headings(self):
        self.assertEqual(
            [r["category"] for r in self.records],
            ["exclusive", "keystone", "notable", "notable", "notable", "notable"],
        )

    def test_row_contents(self):
        first = self.records[0]
        self.assertEqual(first["oils"], ["Prismatic Oil", "Opalescent Oil", "Golden Oil"])
        self.assertEqual(first["notable"], "Crusader")
        self.assertEqual(
            first["stats"], ["8% increased maximum Mana", "Transfiguration of Mind"]
        )

    def test_repeated_oils_are_preserved(self):
        self.assertEqual(self.records[1]["oils"], ["Prismatic Oil"] * 3)

    def test_nested_table_does_not_shift_columns(self):
        nested = self.records[3]
        self.assertEqual(nested["notable"], "Nested Table Case")
        self.assertEqual(nested["stats"], ["10% increased Attack Speed"])

    def test_red_link_notable_has_no_wiki_tooltip_suffix(self):
        # The wiki's title attribute reads "Survivalist (page does not exist)".
        self.assertEqual(self.records[4]["notable"], "Survivalist")

    def test_broken_icon_alt_text_is_not_part_of_the_name(self):
        self.assertEqual(self.records[5]["notable"], "Shining Justice")

    def test_oils_run_from_the_most_common_to_the_rarest(self):
        # Prismatic carries tier 0 on the wiki but drops at Golden's level, so
        # it belongs at the rare end rather than in front of Clear.
        oils = scraper.oils_from(self.records, min_oils=1)
        self.assertEqual(
            [o["name"] for o in oils],
            [
                "Clear Oil",
                "Sepia Oil",
                "Amber Oil",
                "Verdant Oil",
                "Teal Oil",
                "Azure Oil",
                "Indigo Oil",
                "Violet Oil",
                "Crimson Oil",
                "Black Oil",
                "Opalescent Oil",
                "Silver Oil",
                "Golden Oil",
                "Prismatic Oil",
            ],
        )
        self.assertEqual([o["rank"] for o in oils][-2:], [13, 14])

    def test_short_page_is_rejected(self):
        with self.assertRaises(ValueError):
            scraper.parse(FIXTURE)


class SiteDataTest(unittest.TestCase):
    """docs/data/ is what GitHub Pages publishes, so it is checked as a product."""

    def setUp(self):
        with open(DATA_PATH, encoding="utf-8") as handle:
            self.data = json.load(handle)

    def test_data_file_is_sane(self):
        data = self.data
        self.assertGreaterEqual(len(data["anointments"]), 400)
        self.assertEqual(len(data["oils"]), 14)
        self.assertTrue(data["updated_at"])
        self.assertNotIn(
            "(page does not exist)",
            " ".join(row["notable"] for row in data["anointments"]),
        )
        self.assertEqual(data["oils"][0]["name"], "Clear Oil")
        self.assertEqual(data["oils"][-1]["name"], "Prismatic Oil")
        ranks = [oil["rank"] for oil in data["oils"]]
        self.assertEqual(ranks, sorted(ranks))
        combos = [tuple(row["oils"]) for row in data["anointments"]]
        self.assertEqual(len(combos), len(set(combos)), "duplicate oil combination")
        for row in data["anointments"]:
            self.assertEqual(len(row["oils"]), 3)
            self.assertTrue(row["notable"])
            self.assertTrue(row["stats"])

    def test_every_oil_has_a_committed_icon(self):
        # Pages has no build step, so a missing icon ships as a coloured disc.
        for oil in self.data["oils"]:
            slug = oil["name"].strip().lower().replace(" ", "-")
            path = os.path.join(ROOT, "docs", "img", "oils", slug + ".png")
            self.assertTrue(os.path.exists(path), f"no icon for {oil['name']}")

    def test_version_file_describes_the_data_file(self):
        # The update bot trusts version.json instead of reading the big file.
        with open(VERSION_PATH, encoding="utf-8") as handle:
            version = json.load(handle)
        self.assertEqual(version["updated_at"], self.data["updated_at"])
        self.assertEqual(version["source"], self.data["source"])
        self.assertEqual(version["counts"]["oils"], len(self.data["oils"]))
        self.assertEqual(version["counts"]["anointments"], len(self.data["anointments"]))
        revision = version["source_revision"]
        if revision is not None:  # a scrape may have run without the API reachable
            self.assertIsInstance(revision["revision_id"], int)
            self.assertTrue(revision["last_modified"])


class SeedOnDeployTest(unittest.TestCase):
    """The database survives a deploy, so the image's seed has to be able to win."""

    def setUp(self):
        self.original = app.connection
        # One file per test: two of these start from an empty database.
        app.connection = db.connect(os.path.join(_TMP.name, self.id() + ".db"))

    def tearDown(self):
        app.connection.close()
        app.connection = self.original

    def fill(self, updated_at):
        db.replace_all(
            app.connection,
            [{"name": "Golden Oil", "rank": 13}],
            [{"category": "notable", "oils": ["Golden Oil"] * 3, "notable": "B", "stats": ["y"]}],
            "http://example.test",
            updated_at=updated_at,
        )

    def test_older_data_is_replaced_by_the_seed(self):
        self.fill("2000-01-01T00:00:00+00:00")
        app._seed_if_newer()
        oils = db.read_all(app.connection)["oils"]
        self.assertEqual(len(oils), 14)
        self.assertEqual(oils[-1]["name"], "Prismatic Oil")

    def test_freshly_scraped_data_is_kept(self):
        self.fill("2999-01-01T00:00:00+00:00")
        app._seed_if_newer()
        self.assertEqual([o["name"] for o in db.read_all(app.connection)["oils"]], ["Golden Oil"])

    def test_empty_database_is_seeded(self):
        app._seed_if_newer()
        self.assertEqual(len(db.read_all(app.connection)["oils"]), 14)


class StorageTest(unittest.TestCase):
    def test_replace_is_a_full_swap(self):
        connection = db.connect(os.path.join(_TMP.name, "swap.db"))
        db.replace_all(
            connection,
            [{"name": "Clear Oil", "rank": 1}],
            [{"category": "notable", "oils": ["Clear Oil"] * 3, "notable": "A", "stats": ["x"]}],
            "http://example.test",
        )
        db.replace_all(
            connection,
            [{"name": "Golden Oil", "rank": 13}],
            [{"category": "notable", "oils": ["Golden Oil"] * 3, "notable": "B", "stats": ["y"]}],
            "http://example.test",
        )
        payload = db.read_all(connection)
        self.assertEqual([o["name"] for o in payload["oils"]], ["Golden Oil"])
        self.assertEqual([a["notable"] for a in payload["anointments"]], ["B"])
        self.assertTrue(payload["updated_at"])


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()

    def test_health(self):
        payload = self.client.get("/api/health").get_json()
        self.assertTrue(payload["ok"])
        self.assertGreaterEqual(payload["anointments"], 400)

    def test_seeded_data_keeps_the_seed_timestamp(self):
        # Otherwise an image built weeks ago would look freshly scraped and
        # would not refresh for another day.
        with open(DATA_PATH, encoding="utf-8") as handle:
            updated_at = json.load(handle)["updated_at"]
        self.assertEqual(self.client.get("/api/health").get_json()["updated_at"], updated_at)

    def test_anointments_payload(self):
        response = self.client.get("/api/anointments")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(len(payload["oils"]), 14)
        self.assertGreaterEqual(len(payload["anointments"]), 400)
        self.assertIn("poewiki.net", payload["source"])

    def test_etag_revalidation(self):
        etag = self.client.get("/api/anointments").headers["ETag"]
        again = self.client.get("/api/anointments", headers={"If-None-Match": etag})
        self.assertEqual(again.status_code, 304)


if __name__ == "__main__":
    unittest.main()
