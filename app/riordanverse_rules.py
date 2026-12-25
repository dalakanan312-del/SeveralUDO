"""Optional Riordanverse demigod scheduling rules."""
from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ChronicleSave, Record


PACK_ID = "riordanverse_decades"

GOD_PARENTS = (
    "Unknown / unclaimed", "Zeus", "Poseidon", "Hades", "Apollo", "Artemis",
    "Ares", "Athena", "Hermes", "Hephaestus", "Aphrodite", "Demeter",
    "Dionysus", "Hera", "Hecate", "Iris", "Hypnos", "Nemesis", "Nike",
    "Tyche", "Janus", "Morpheus", "Bellona", "Khione", "Other / custom",
)

# The tier is a tracker setting for relative monster attention. The Big Three
# receive the highest base tier; other Olympians and Hecate receive the next.
_PARENT_TIERS = {
    "zeus": 3, "jupiter": 3, "poseidon": 3, "neptune": 3,
    "hades": 3, "pluto": 3,
    "apollo": 2, "artemis": 2, "diana": 2, "ares": 2, "mars": 2,
    "athena": 2, "minerva": 2, "hermes": 2, "mercury": 2,
    "hephaestus": 2, "vulcan": 2, "dionysus": 2, "bacchus": 2,
    "aphrodite": 2, "venus": 2, "demeter": 2, "ceres": 2,
    "hera": 2, "juno": 2, "hecate": 2,
}

RESULT_RULES = (
    "1-3: Brief hunt against a minor monster; 4-6: Challenging monster hunt; "
    "7-9: Dangerous hunt with serious injury risk; 10-12: Lethal hunt against a major threat"
)

# Names are drawn from the published Riordanverse mythological cast. The
# prompts below are new tracker text, written as short, reusable scene hooks.
MONSTER_TABLE = (
    "Minotaur", "Fury", "Medusa", "Chimera", "Hydra", "Nemean Lion",
    "Manticore", "Cyclops", "Sirens", "Dracaenae", "Empousai",
    "Laistrygonian Giants", "Sphinx", "Hellhound", "Scylla and Charybdis",
)

THREAT_TABLE = (
    "A mortal has noticed a monster following the demigod.",
    "A protected route has become unsafe after dark.",
    "A valuable object is drawing dangerous attention.",
    "The demigod's scent has been exposed during a crowded public event.",
    "A missing camper or ally may be held nearby.",
    "A monster is guarding the only safe way through the area.",
    "An old boundary or ward has stopped working.",
    "A message from an ally arrives with a warning and an unclear location.",
    "A monster has mistaken a friend or family member for the demigod.",
    "The group must protect a route while civilians move through it.",
)

BATTLE_TABLE = (
    "The first strike comes from above while the group crosses open ground.",
    "A narrow passage turns the fight into a contest over who can hold the line.",
    "The monster attacks during an evacuation, splitting the group across two exits.",
    "A sudden change in weather hides the monster's approach and complicates the escape.",
    "A decoy draws the monster away, leaving the demigod to choose between pursuit and rescue.",
    "The monster retreats toward a hazard that could trap both sides.",
    "The fight breaks out in a place where every missed strike risks damaging something important.",
    "An ally creates an opening, but only briefly; the demigod must act before it closes.",
    "The monster changes tactics after its first attack, forcing the group to rethink its plan.",
    "A second threat appears at the edge of the battle just as the first one is cornered.",
    "The monster tries to separate the demigod from their weapon and companions.",
    "The group wins a short pause and must choose whether to press the attack or withdraw.",
)


def enabled(save: ChronicleSave) -> bool:
    return PACK_ID in set((save.settings or {}).get("selected_rule_packs") or [])


def is_demigod(save: ChronicleSave, sim: Record) -> bool:
    value = (sim.data or {}).get("riordanverse_demigod")
    tagged = value is True or str(value or "").strip().casefold() in {"1", "true", "yes", "on"}
    return enabled(save) and tagged


def parent_name(sim: Record) -> str:
    return str((sim.data or {}).get("riordanverse_god_parent") or "Unknown / unclaimed").strip() or "Unknown / unclaimed"


def parent_tier(parent: str) -> int:
    return _PARENT_TIERS.get(str(parent or "").strip().casefold(), 1)


def power_rating(sim: Record) -> int:
    try:
        return max(1, min(5, int((sim.data or {}).get("riordanverse_power_rating", 3))))
    except (TypeError, ValueError):
        return 3


def age_band(save: ChronicleSave, sim: Record) -> tuple[str, int]:
    data = sim.data or {}
    try:
        birth = int(data.get("birth_global_day", sim.global_day))
    except (TypeError, ValueError):
        return "Age unknown", 0
    years = max(0, (int(save.global_day or 1) - birth) // max(1, int(save.days_per_year or 1)))
    if years < 10:
        return "Under 10", 0
    if years < 15:
        return "10–14", 1
    return "15+", 2


def parameters(save: ChronicleSave, sim: Record) -> dict:
    parent = parent_name(sim)
    tier = parent_tier(parent)
    power = power_rating(sim)
    band, age_pressure = age_band(save, sim)
    # More powerful, more notable, and older demigods draw hunts more often.
    interval = max(1, 8 - tier - power - age_pressure)
    # Parent and power also raise the severity range on a d6 encounter check.
    severity_modifier = max(0, tier + power - 2)
    lethal_faces = max(0, min(6, severity_modifier - 3))
    return {
        "parent": parent,
        "parent_threat_tier": tier,
        "power": power,
        "age_band": band,
        "frequency_years": interval,
        "severity_modifier": severity_modifier,
        "lethal_chance_percent": round(lethal_faces * 100 / 6),
        "die": f"d6+{severity_modifier}" if severity_modifier else "d6",
    }


def profile_fields(form) -> dict:
    """Normalize and validate immortal and demigod controls shared by Sim forms."""
    immortal_raw = str(form.get("immortal") or "").strip().casefold()
    raw = str(form.get("riordanverse_demigod") or "").strip().casefold()
    demigod = raw in {"1", "true", "yes", "on"}
    parent = str(form.get("riordanverse_god_parent") or "").strip()
    if demigod and not parent:
        parent = "Unknown / unclaimed"
    raw_power = str(form.get("riordanverse_power_rating") or "3").strip()
    try:
        power = int(raw_power)
    except (TypeError, ValueError):
        raise ValueError("Demigod power rating must be a number from 1 to 5.") from None
    if not 1 <= power <= 5:
        raise ValueError("Demigod power rating must be a number from 1 to 5.")
    return {
        "immortal": immortal_raw in {"1", "true", "yes", "on"},
        "riordanverse_demigod": demigod,
        "riordanverse_god_parent": parent,
        "riordanverse_power_rating": power,
    }


def random_battle(sim: Record, day: int, notes: str = "") -> dict:
    return {
        "sim_id": sim.id,
        "monster_names": secrets.choice(MONSTER_TABLE),
        "threat": secrets.choice(THREAT_TABLE),
        "battle_description": secrets.choice(BATTLE_TABLE),
        "player_notes": str(notes or "").strip(),
        "table_source": "Monster names: Chiron's Guide to Greek Mythology and Read Riordan's In Memory of Fallen Monsters; threat and battle prompts: original tracker entries",
        "table_version": 1,
        "recorded_global_day": int(day),
    }


def _retire(session: Session, save: ChronicleSave, roll: Record, reason: str) -> None:
    from .domain import journal
    base = roll.version
    roll.deleted = True
    roll.data = {**(roll.data or {}), "retired_reason": reason, "retired_global_day": save.global_day}
    roll.version += 1
    journal(session, roll, "delete", base)


def _death_day(sim: Record) -> int | None:
    try:
        return int((sim.data or {}).get("death_global_day"))
    except (TypeError, ValueError):
        return None


def schedule_hunts(session: Session, save: ChronicleSave, sims: list[Record] | None = None,
                   *, create: bool = True) -> int:
    """Keep one pending hunt per tagged demigod and preserve completed history."""
    from .domain import journal

    if sims is None:
        sims = list(session.scalars(select(Record).where(
            Record.save_id == save.id, Record.kind == "sim", Record.deleted.is_(False),
        )))
    by_id = {sim.id: sim for sim in sims if not sim.deleted}
    all_hunts = list(session.scalars(select(Record).where(
        Record.save_id == save.id, Record.kind == "roll", Record.deleted.is_(False),
    )))
    hunts = [roll for roll in all_hunts if (roll.data or {}).get("riordanverse_monster_hunt")]
    changed = 0
    active = enabled(save)

    for roll in hunts:
        data = roll.data or {}
        sim = by_id.get(str(data.get("sim_id") or ""))
        if data.get("completed"):
            continue
        death_day = _death_day(sim) if sim else None
        if (not active or not sim or not is_demigod(save, sim)
                or sim.data.get("death_confirmed") or sim.data.get("game_was_dead")
                or (death_day is not None and (death_day <= int(save.global_day or 1)
                    or int(roll.global_day or 10**12) >= death_day))):
            _retire(session, save, roll, "Riordanverse hunt no longer applies to this Sim")
            changed += 1

    if not active or not create:
        return changed

    for sim in sims:
        death_day = _death_day(sim)
        if (not is_demigod(save, sim) or sim.deleted or (sim.data or {}).get("death_confirmed")
                or (sim.data or {}).get("game_was_dead")
                or (death_day is not None and death_day <= int(save.global_day or 1))):
            continue
        sim_hunts = [roll for roll in hunts if not roll.deleted and str((roll.data or {}).get("sim_id") or "") == sim.id]
        completed = [roll for roll in sim_hunts if (roll.data or {}).get("completed")]
        pending = sorted((roll for roll in sim_hunts if not (roll.data or {}).get("completed")),
                         key=lambda roll: (int(roll.global_day or 10**12), roll.created_at, roll.id))
        keeper = pending[0] if pending else None
        for duplicate in pending[1:]:
            _retire(session, save, duplicate, "Duplicate Riordanverse monster-hunt obligation")
            changed += 1

        params = parameters(save, sim)
        data = {
            "sim_id": sim.id,
            "sim_name": sim.label,
            "roll_type": "Riordanverse Monster Hunt",
            "source": f"riordanverse-hunt:{sim.id}",
            "riordanverse_monster_hunt": True,
            "riordanverse_god_parent": params["parent"],
            "riordanverse_parent_threat_tier": params["parent_threat_tier"],
            "riordanverse_power_rating": params["power"],
            "riordanverse_age_band": params["age_band"],
            "riordanverse_frequency_years": params["frequency_years"],
            "riordanverse_severity_modifier": params["severity_modifier"],
            "riordanverse_lethal_chance_percent": params["lethal_chance_percent"],
            "die": params["die"],
            "bad_results": "10-12",
            "result_rules": RESULT_RULES,
            "nonlethal": False,
            "failure_is_lethal": True,
            "modifier_notes": (f"{params['parent']} · threat tier {params['parent_threat_tier']} · "
                               f"power {params['power']}/5 · age {params['age_band']} · "
                               f"hunt every {params['frequency_years']} challenge year(s) · "
                               f"{params['lethal_chance_percent']}% lethal chance"),
            "completed": False,
            "source_notes": (
                f"Monster attention is based on {params['parent']} (threat tier {params['parent_threat_tier']}), "
                f"power {params['power']}/5, and age band {params['age_band']}. "
                f"The next hunt is scheduled every {params['frequency_years']} challenge year(s). "
                f"Results 10–12 are lethal ({params['lethal_chance_percent']}% on this {params['die']} roll); "
                "the d6 modifier makes that chance rise with parent threat and power."
            ),
        }
        if keeper:
            old = dict(keeper.data or {})
            comparable_keys = tuple(data)
            configuration_changed = any(old.get(key) != data.get(key) for key in comparable_keys if key not in {"sim_name", "source_notes"})
            name_changed = old.get("sim_name") != sim.label or keeper.label != f"{sim.label} — Monster Hunt"
            if configuration_changed or name_changed:
                due = int(keeper.global_day or save.global_day)
                # Keep already-due hunts due. Future hunts restart from today
                # when the demigod's parent, power, or age band changes.
                if configuration_changed and due > int(save.global_day or 1):
                    interval_days = params["frequency_years"] * max(1, int(save.days_per_year or 1))
                    due = max(int(save.global_day or 1), _latest_completion_day(completed, save)) + interval_days
                if death_day is not None and due >= death_day:
                    _retire(session, save, keeper, "Demigod dies before the next monster hunt")
                    changed += 1
                    continue
                data.update({"due_global_day": due,
                             "rescheduled_from_global_day": keeper.global_day if due != keeper.global_day else old.get("rescheduled_from_global_day")})
                base = keeper.version
                keeper.global_day = due
                keeper.label = f"{sim.label} — Monster Hunt"
                keeper.data = data
                keeper.version += 1
                journal(session, keeper, "upsert", base)
                changed += 1
            continue

        base_day = max(int(save.global_day or 1), _latest_completion_day(completed, save))
        due = base_day + params["frequency_years"] * max(1, int(save.days_per_year or 1))
        if death_day is not None and due >= death_day:
            continue
        roll = Record(save_id=save.id, kind="roll", label=f"{sim.label} — Monster Hunt", global_day=due,
                      data={**data, "due_global_day": due})
        session.add(roll)
        session.flush()
        journal(session, roll, "upsert", 0)
        hunts.append(roll)
        changed += 1
    return changed


def _latest_completion_day(rolls: list[Record], save: ChronicleSave) -> int:
    days = []
    for roll in rolls:
        data = roll.data or {}
        try:
            days.append(int(data.get("completed_global_day", roll.global_day or save.global_day)))
        except (TypeError, ValueError):
            continue
    return max(days, default=int(save.global_day or 1))
