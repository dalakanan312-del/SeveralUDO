"""Coverage for optional Riordanverse demigod scheduling and hunt consequences."""
from html import unescape
import unittest

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import domain, riordanverse_rules
from app.db import Base
from app.models import ChronicleSave, Record, Workspace
from tests.test_preview_confirmation import ConfirmationTests


class RiordanverseRuleTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        workspace = Workspace(name="Riordanverse rule tests")
        self.session.add(workspace)
        self.session.flush()
        self.save = ChronicleSave(
            workspace_id=workspace.id,
            name="Camp test",
            global_day=100,
            start_year=979,
            days_per_year=4,
            settings={"automation_enabled": True, "selected_rule_packs": [riordanverse_rules.PACK_ID]},
        )
        self.session.add(self.save)
        self.session.flush()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def sim(self, label="Percy", **data):
        row = Record(
            save_id=self.save.id,
            kind="sim",
            label=label,
            global_day=data.get("birth_global_day", 40),
            data={"birth_global_day": 40, "riordanverse_demigod": True, **data},
        )
        self.session.add(row)
        self.session.flush()
        return row

    def rule(self, label, age):
        row = Record(
            save_id=self.save.id,
            kind="roll_rule",
            label=label,
            data={"age_days": age, "die": "d20", "bad_results": "1", "active": True,
                  "core_ruleset_id": "severaludo"},
        )
        self.session.add(row)
        self.session.flush()
        return row

    def rolls(self):
        return list(self.session.scalars(select(Record).where(
            Record.save_id == self.save.id,
            Record.kind == "roll",
            Record.deleted.is_(False),
        )))

    def test_parent_power_and_age_change_hunt_frequency_and_severity(self):
        under_ten = self.sim(
            "Low profile", birth_global_day=100,
            riordanverse_god_parent="Unknown / unclaimed", riordanverse_power_rating=1,
        )
        basic = riordanverse_rules.parameters(self.save, under_ten)
        self.assertEqual(basic["frequency_years"], 6)
        self.assertEqual(basic["lethal_chance_percent"], 0)

        high_power = self.sim(
            "Strong demigod", birth_global_day=100,
            riordanverse_god_parent="Poseidon", riordanverse_power_rating=5,
        )
        strong = riordanverse_rules.parameters(self.save, high_power)
        self.assertLess(strong["frequency_years"], basic["frequency_years"])
        self.assertGreater(strong["lethal_chance_percent"], basic["lethal_chance_percent"])

        growing = self.sim(
            "Growing demigod", birth_global_day=100,
            riordanverse_god_parent="Apollo", riordanverse_power_rating=2,
        )
        child_frequency = riordanverse_rules.parameters(self.save, growing)["frequency_years"]
        growing.data = {**growing.data, "birth_global_day": 60}
        teen_frequency = riordanverse_rules.parameters(self.save, growing)["frequency_years"]
        growing.data = {**growing.data, "birth_global_day": 40}
        older_frequency = riordanverse_rules.parameters(self.save, growing)["frequency_years"]
        self.assertGreater(child_frequency, teen_frequency)
        self.assertGreater(teen_frequency, older_frequency)

    def test_toggle_replaces_demigod_aging_rolls_with_one_hunt_and_restores_aging(self):
        demigod = self.sim("Annabeth", birth_global_day=40,
                           riordanverse_god_parent="Athena", riordanverse_power_rating=3)
        mortal = self.sim("Rachel", birth_global_day=40, riordanverse_demigod=False)
        birth = self.rule("Being Born", 0)
        infant = self.rule("Infant", 4)
        stale = Record(
            save_id=self.save.id,
            kind="roll",
            label="Annabeth — Being Born",
            global_day=100,
            data={"sim_id": demigod.id, "roll_type": "Being Born", "source": f"aging:{demigod.id}:{birth.id}",
                  "completed": False},
        )
        self.session.add(stale)
        self.session.flush()

        domain.schedule_rolls(self.session, self.save)
        self.session.flush()
        self.assertTrue(stale.deleted)
        active = self.rolls()
        hunts = [row for row in active if row.data.get("riordanverse_monster_hunt")]
        aging = [row for row in active if str(row.data.get("source") or "").startswith("aging:")]
        self.assertEqual(len(hunts), 1)
        self.assertEqual(hunts[0].data["sim_id"], demigod.id)
        self.assertTrue(all(row.data["sim_id"] == mortal.id for row in aging))
        self.assertNotIn(f"aging:{demigod.id}:{infant.id}", {row.data.get("source") for row in active})

        self.save.settings = {**self.save.settings, "selected_rule_packs": []}
        domain.schedule_rolls(self.session, self.save)
        self.session.flush()
        self.assertTrue(hunts[0].deleted)
        restored = [row for row in self.rolls() if str(row.data.get("source") or "").startswith("aging:")]
        self.assertTrue(any(row.data["sim_id"] == demigod.id for row in restored))

    def test_immortal_toggle_skips_birth_and_life_stage_rolls_without_riordanverse_rules(self):
        self.save.settings = {**self.save.settings, "selected_rule_packs": []}
        immortal = self.sim("Athena", birth_global_day=100,
                            riordanverse_demigod=False, immortal=True)
        mortal = self.sim("Mortal", birth_global_day=100,
                          riordanverse_demigod=False, immortal=False)
        birth = self.rule("Being Born", 0)
        self.rule("Infant", 4)
        stale = Record(
            save_id=self.save.id,
            kind="roll",
            label="Athena — Being Born",
            global_day=100,
            data={"sim_id": immortal.id, "roll_type": "Being Born",
                  "source": f"aging:{immortal.id}:{birth.id}", "completed": False},
        )
        self.session.add(stale)
        self.session.flush()

        domain.schedule_rolls(self.session, self.save)
        self.session.flush()

        self.assertTrue(stale.deleted)
        self.assertEqual(
            stale.data["retired_reason"],
            "Immortal beings do not receive ordinary birth or life-stage rolls",
        )
        active_aging = [row for row in self.rolls()
                        if str(row.data.get("source") or "").startswith("aging:")]
        self.assertEqual({row.data["sim_id"] for row in active_aging}, {mortal.id})
        self.assertTrue(riordanverse_rules.profile_fields({"immortal": "true"})["immortal"])
        self.assertFalse(riordanverse_rules.profile_fields({})["immortal"])

    def test_hunt_is_scheduled_at_configured_cadence_and_repeats_after_completion(self):
        demigod = self.sim("Percy", riordanverse_god_parent="Poseidon", riordanverse_power_rating=5)
        self.assertEqual(riordanverse_rules.schedule_hunts(self.session, self.save, [demigod]), 1)
        first = next(row for row in self.rolls() if row.data.get("riordanverse_monster_hunt"))
        self.assertEqual(first.global_day, self.save.global_day + self.save.days_per_year)
        first.data = {**first.data, "completed": True, "completed_global_day": self.save.global_day,
                      "actual": 1, "outcome": "Brief hunt"}
        self.session.flush()

        self.assertEqual(riordanverse_rules.schedule_hunts(self.session, self.save, [demigod]), 1)
        active_hunts = [row for row in self.rolls() if row.data.get("riordanverse_monster_hunt")]
        pending = [row for row in active_hunts if not row.data.get("completed")]
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].global_day, self.save.global_day + self.save.days_per_year)

    def test_random_battle_uses_table_values_and_keeps_player_notes(self):
        demigod = self.sim()
        result = riordanverse_rules.random_battle(demigod, self.save.global_day, "The shield was damaged.")
        self.assertIn(result["monster_names"], riordanverse_rules.MONSTER_TABLE)
        self.assertIn(result["threat"], riordanverse_rules.THREAT_TABLE)
        self.assertIn(result["battle_description"], riordanverse_rules.BATTLE_TABLE)
        self.assertEqual(result["player_notes"], "The shield was damaged.")


class RiordanverseLethalPreviewTests(unittest.TestCase):
    setUp = ConfirmationTests.setUp
    tearDown = ConfirmationTests.tearDown
    add = ConfirmationTests.add
    headers = ConfirmationTests.headers
    preview = ConfirmationTests.preview
    confirm = ConfirmationTests.confirm

    def test_randomized_battle_is_saved_and_shown_on_the_sim_profile(self):
        from app import riordanverse_rules

        sim = self.f.people[0]
        sim.data = {**sim.data, "riordanverse_demigod": True,
                    "riordanverse_god_parent": "Athena", "riordanverse_power_rating": 3}
        self.f.save.settings = {
            **self.f.save.settings,
            "selected_rule_packs": [riordanverse_rules.PACK_ID],
        }
        self.f.session.commit()

        response = self.client.post(
            f"/sims/{sim.id}/riordanverse-battles/randomize",
            data={"battle_global_day": "90", "battle_notes": "The shield was damaged."},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 303, response.text)
        self.f.session.expire_all()
        battle = self.f.session.scalar(select(Record).where(
            Record.save_id == self.f.save.id,
            Record.kind == "riordanverse_battle",
            Record.data["sim_id"].as_string() == sim.id,
        ))
        self.assertIsNotNone(battle)
        self.assertIn(battle.data["monster_names"], riordanverse_rules.MONSTER_TABLE)
        self.assertIn(battle.data["threat"], riordanverse_rules.THREAT_TABLE)
        self.assertIn(battle.data["battle_description"], riordanverse_rules.BATTLE_TABLE)
        html = unescape(self.client.get(f"/sims/{sim.id}").text)
        self.assertIn("Monster battles", html)
        for displayed in (battle.data["monster_names"], battle.data["threat"],
                          battle.data["battle_description"], "The shield was damaged."):
            self.assertIn(displayed, html)

    def test_lethal_hunt_preview_confirmation_schedules_monster_death(self):
        from app import riordanverse_rules

        sim = self.f.people[0]
        sim.data = {**sim.data, "birth_global_day": 40, "riordanverse_demigod": True,
                    "riordanverse_god_parent": "Poseidon", "riordanverse_power_rating": 5}
        self.f.save.settings = {
            **self.f.save.settings,
            "automation_enabled": True,
            "selected_rule_packs": [riordanverse_rules.PACK_ID],
        }
        self.f.session.commit()
        riordanverse_rules.schedule_hunts(self.f.session, self.f.save, [sim])
        hunt = next(row for row in self.f.session.scalars(select(Record).where(
            Record.save_id == self.f.save.id, Record.kind == "roll", Record.deleted.is_(False),
        )) if row.data.get("riordanverse_monster_hunt"))

        ticket = self.preview(hunt, actual=10)
        self.confirm(ticket)
        self.f.session.refresh(sim)
        self.f.session.refresh(hunt)
        self.assertTrue(hunt.data["completed"])
        self.assertEqual(hunt.data["outcome"], "Lethal hunt against a major threat")
        self.assertEqual(sim.data["cause_of_death"], "Killed by a monster during a hunt")
        self.assertIsNotNone(sim.data.get("death_global_day"))


if __name__ == "__main__":
    unittest.main()
