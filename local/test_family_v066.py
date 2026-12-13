import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock

import family_access as access
import family_analytics as analytics
import family_catalog as catalog
import family_memory as mem
import family_planner as planner
from history_readonly import HistoryReader, parse_discovery


def recipe(number, title=None):
    return {"kind": "official", "id": f"r{number}", "title": title or f"Recette {number}"}


class FamilyV066Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = mem.initialize(Path(tmp.name) / "family.sqlite3")

    async def test_collections_resume_and_keep_classification(self):
        api = AsyncMock()
        page = [{"id": "meals", "name": "Repas", "chapters": [{"recipes": [recipe(1), recipe(1)]}]}]
        api.get_custom_collections.side_effect = [page, RuntimeError("offline"), []]
        first = await catalog.import_collections(self.path, api, "personal", delay=0)
        self.assertEqual((first["status"], first["next_page"]), ("retryable", 1))
        catalog.classify(self.path, "personal", "meals", "weekday")
        second = await catalog.import_collections(self.path, api, "personal", delay=0)
        self.assertEqual(second["status"], "observed")
        self.assertEqual(api.get_custom_collections.await_args.kwargs, {"page": 1})
        api.get_custom_collections.side_effect = [page, page]
        restarted = await catalog.import_collections(self.path, api, "personal", restart=True, delay=0)
        self.assertEqual(restarted["status"], "repeated_page")
        collection = catalog.catalog(self.path)["collections"][0]
        self.assertEqual((collection["recipe_count"], collection["function"]), (1, "weekday"))

    async def test_created_and_managed_imports(self):
        api = AsyncMock()
        api.get_managed_collections.side_effect = [[{"id": "followed", "name": "Suivie",
                                                   "chapters": [{"recipes": [recipe(3)]}]}], []]
        api.list_custom_recipes.return_value = [{"id": "local_1", "name": "Création"}]
        self.assertEqual((await catalog.import_collections(self.path, api, "managed", delay=0))["status"], "observed")
        self.assertEqual((await catalog.import_collections(self.path, api, "created"))["status"], "snapshot_unverified")
        self.assertEqual([(r["source"], r["recipe_count"]) for r in catalog.catalog(self.path)["collections"]],
                         [("created", 1), ("managed", 1)])
        self.assertTrue(mem.verify(self.path))

    async def test_enrichment_preserves_known_payload_and_paces_resume(self):
        with mem.write(self.path) as c:
            for number in range(1, 4):
                mem.upsert_recipe(c, recipe(number))
        details = {**recipe(1), "ingredients": [{"quantity": None}], "nutrition": None}
        reader = AsyncMock()
        reader.details.side_effect = [details, RuntimeError("fixture offline"), recipe(3)]
        result = await catalog.enrich(self.path, reader, limit=2, delay=0)
        self.assertEqual((result["attempted"], result["cached"], result["errors"]), (2, 1, 1))
        result = await catalog.enrich(self.path, reader, limit=2, delay=0)
        self.assertEqual((result["attempted"], result["cached"], result["errors"]), (1, 2, 1))
        with mem.write(self.path) as c:
            c.execute("UPDATE bridge_recipe_detail SET next_attempt=? WHERE recipe_id='r1'", ("2020-01-01",))
        reader.details.side_effect = RuntimeError("offline on refresh")
        await catalog.enrich(self.path, reader, delay=0)
        with mem.connection(self.path, True) as c:
            raw = c.execute("SELECT payload,error FROM bridge_recipe_detail WHERE recipe_id='r1'").fetchone()
        self.assertEqual(json.loads(raw["payload"]), details)
        self.assertIsNotNone(raw["error"])

    def test_profile_scenarios_associations_exclusions_locks_and_backup(self):
        dates = ["2025-01-01", "2025-01-02"]
        items = [recipe(i) for i in range(1, 7)] + [recipe(20), recipe(100, "Mouture du café")]
        mem.import_calendar(self.path, {"days": [{"date": d, "known": True, "entries": items} for d in dates]}, dates)
        planner.save_traits(self.path, "official", "r20", {"category": "side"})
        with mem.write(self.path) as c:
            for number in range(7, 17):
                mem.upsert_recipe(c, recipe(number))
        for i in range(1, 17):
            planner.save_traits(self.path, "official", f"r{i}", {"protein": "poulet" if i % 2 else "tofu",
                "minutes": 15, "ingredients": ["noix"] if i == 16 else ["riz"]})
        profile = planner.save_profile(self.path, {"excluded_ingredients": ["noix"], "max_minutes": 30,
            "contexts": [{"start": "2025-01-20", "end": "2025-01-20", "kind": "travel"}]})
        self.assertIsNone(profile["max_kcal"])
        self.assertEqual(planner.profile(self.path), profile)
        output = planner.generate(self.path, "2025-01-07")
        self.assertEqual(output, planner.generate(self.path, "2025-01-07"))
        family = output["scenarios"].values()
        self.assertEqual([sum(not row["familiar"] for row in rows) for rows in family], [2, 3, 5])
        self.assertTrue(any(m["side"] and m["side"]["id"] == "r20" for m in output["scenarios"]["continuity"]))
        planner.lock(self.path, "2025-01-08", "official", "r7")
        output = planner.generate(self.path, "2025-01-07", 30)
        for meals in output["scenarios"].values():
            self.assertEqual(len(meals), 30)
            self.assertEqual(meals[1]["main"]["id"], "r7")
            self.assertTrue(meals[1]["locked"])
            self.assertIsNone(meals[13]["main"])
            self.assertFalse({"r16", "r100"} & {m["main"]["id"] for m in meals if m["main"]})
        self.assertEqual(len(planner.generate(self.path, "2025-01-07", 90)["scenarios"]["balance"]), 90)
        before = mem.summary(self.path)
        backup = mem.backup(self.path, self.path.with_name("backup.sqlite3"))
        self.assertEqual(mem.summary(backup), before)
        with mem.connection(backup, True) as c:
            self.assertTrue(all(row["strict"] for row in c.execute("PRAGMA table_list") if row["name"].startswith("bridge_")))
        self.assertEqual(planner.generate(backup, "2025-01-07", 30), output)

    def test_scenario_selection_is_local_and_rejects_stale_preview(self):
        with mem.write(self.path) as c:
            mem.upsert_recipe(c, recipe(1))
            mem.upsert_recipe(c, recipe(2))
        start = "2025-01-07"
        preview = planner.generate(self.path, start)
        planner.lock(self.path, start, "official", "r2")
        with self.assertRaises(ValueError):
            planner.select_scenario(self.path, start, 7, "balance", preview["revisions"]["balance"])
        self.assertEqual(planner.selected(self.path, start, start), [])
        preview = planner.generate(self.path, start)
        planner.select_scenario(self.path, start, 7, "balance", preview["revisions"]["balance"])
        self.assertEqual(planner.selected(self.path, start, start),
                         [{"day": start, "mode": "balance", "main": "Recette 2", "side": None}])
        self.assertEqual(mem.summary(self.path)["counts"]["planned"], 0)

    def test_sessions_expire_and_can_be_revoked(self):
        access.set_account(self.path, "person_a", "example-only-password", "admin")
        access.set_account(self.path, "person_b", "example-other-password", "planner")
        self.assertIsNone(access.login(self.path, "person_b", "invalid"))
        first = access.login(self.path, "person_a", "example-only-password")
        second = access.login(self.path, "person_b", "example-other-password")
        self.assertEqual(access.role(self.path, first), "admin")
        self.assertEqual(access.role(self.path, second), "planner")
        access.revoke_user(self.path, "person_a")
        self.assertIsNone(access.role(self.path, first))
        self.assertEqual(access.role(self.path, second), "planner")
        with mem.write(self.path) as c:
            c.execute("UPDATE bridge_session SET expires_at=?", (dt.date(2020, 1, 1).isoformat(),))
        self.assertIsNone(access.role(self.path, second))

    async def test_discovery_uses_only_qualified_get_paths(self):
        reader = HistoryReader(None, None)
        reader._read = AsyncMock(side_effect=lambda path, parser: {"path": path})
        for source, rid, path in (
            ("recommendations", None, "/recommender/web/fr-CA/foryou"),
            ("similar", "r10", "/recommender/mobile/simrec/r10"),
            ("bookmarks", None, "/organize/fr-CA/api/bookmark"),
        ):
            self.assertEqual((await reader.discovery(source, rid))["path"], path)
        with self.assertRaises(ValueError):
            await reader.discovery("similar", "r10/other")
        entries = [{"id": "r1", "title": "Exemple"}, {"id": "r1", "title": "Duplicata"}, {}]
        for source, payload in (
            ("recommendations", {"stripes": [{"recipes": entries}]}),
            ("similar", entries),
            ("bookmarks", {"bookmarks": [{"recipe": r} for r in entries]}),
        ):
            result = parse_discovery(payload, source, 1)
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["recipes"], [recipe(1, "Exemple")])
        with self.assertRaises(ValueError):
            parse_discovery({}, "bookmarks", 10)
