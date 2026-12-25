"""Monte Carlo sandbox for the Riordanverse add-on.

Runs are isolated from ChronicleSave/Record data: this module never mutates a
player's dynasty. All stochastic decisions use a local seeded RNG.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import random
from typing import Any


COUNTRIES = ("England", "France", "Holy Roman Empire", "Italy", "Spain", "Greece", "Scandinavia", "Ireland", "Egypt", "United States")


@dataclass
class Person:
    age: int
    country: str
    demigod: bool = False
    supernatural: bool = False
    alive: bool = True
    parent_demigod: bool = False
    generation: int = 0
    has_reproduced: bool = False
    quest_completed: bool = False


def _mortality_probability(age: int, era: str) -> float:
    """Provisional annual mortality curve; replace with the exact UDO chart."""
    if era == "pre1700":
        if age < 1: return 0.24
        if age < 5: return 0.10
        if age < 15: return 0.025
        if age < 30: return 0.018
        if age < 45: return 0.028
        if age < 60: return 0.065
        return min(0.34, 0.12 + (age - 60) * 0.012)
    if age < 1: return 0.035
    if age < 15: return 0.002
    if age < 45: return 0.004
    if age < 65: return 0.012
    return min(0.28, 0.035 + (age - 65) * 0.009)


def _new_child(rng: random.Random, parent: Person, country: str, generation: int, stats: Counter) -> Person:
    inherited = parent.demigod
    roll = rng.randint(1, 100)
    # Demigod parentage takes precedence over the population ancestry roll.
    demigod = inherited or roll <= 3
    supernatural = False if demigod else roll <= 20
    stats["births"] += 1
    stats["demigod_births"] += int(demigod)
    stats["supernatural_births"] += int(supernatural)
    return Person(0, country, demigod, supernatural, True, inherited, generation)


def run_iteration(*, start_year: int, years: int, families: int, migration_rate: float,
                  seed: int, canon_event_rate: float = 0.15) -> dict[str, Any]:
    rng = random.Random(seed)
    people: list[Person] = []
    stats: Counter = Counter()
    for _ in range(families):
        people.append(Person(rng.randint(18, 38), "England", False, False, True, False, 0))
        people.append(Person(rng.randint(18, 38), "England", False, False, True, False, 0))
    country_counts = Counter()
    event_counts = Counter()
    quest_deaths = 0
    encounter_count = 0
    quest_count = 0
    migration_count = 0
    for year_offset in range(years):
        year = start_year + year_offset
        era = "pre1700" if year < 1700 else "modern"
        # Annual supernatural checks and mortality are evaluated on each living person.
        newborns: list[Person] = []
        for person in people:
            if not person.alive:
                continue
            if rng.random() < _mortality_probability(person.age, era):
                person.alive = False
                stats["deaths"] += 1
                stats["deaths_" + ("demigod" if person.demigod else "mortal")] += 1
                continue
            if person.age == 10:
                stats["age10_checks"] += 1
                if rng.randint(1, 20) <= 2:  # 10% encounter chance
                    encounter_count += 1
                    stats["monster_encounters"] += 1
                    consequence = rng.randint(1, 6)
                    event_counts["monster_consequence_" + str(consequence)] += 1
            if person.demigod and 12 <= person.age <= 25 and rng.random() < 0.035:
                quest_count += 1
                stats["quests"] += 1
                difficulty = rng.randint(1, 6)
                outcome = rng.randint(1, 20)
                death_chance = max(0.01, min(0.20, 0.05 + (difficulty - 3) * 0.02))
                # One D20 resolution, rather than stacking an independent death roll.
                fatal_faces = max(1, round(death_chance * 20))
                if outcome <= fatal_faces:
                    person.alive = False
                    quest_deaths += 1
                    stats["quest_deaths"] += 1
                else:
                    person.quest_completed = outcome >= 8
                    event_counts["quest_success" if outcome >= 8 else "quest_complication"] += 1
                    # Canon-inspired companion roll: 0/1/2/3 companions weighted 3/1/1/1.
                    companion_roll = rng.randint(1, 6)
                    companions = 0 if companion_roll <= 3 else companion_roll - 3
                    stats["quest_companions"] += companions
                    event_counts["quest_companions_" + str(companions)] += 1
                    if outcome >= 18:
                        stats["prophecy_triggers"] += 1
                        event_counts["prophecy_after_major_quest"] += 1
            # Divine intervention: D20 on eligible annual supernatural trigger.
            if person.demigod and rng.random() < canon_event_rate:
                stats["divine_trigger_checks"] += 1
                if rng.randint(1, 20) >= 11:
                    stats["divine_interventions"] += 1
            # Adult reproduction: each adult gets a chance to form a family; 0-12 children.
            fertility_hazard = 0.014 if year < 1700 else 0.009
            if 18 <= person.age <= 40 and not person.has_reproduced and rng.random() < fertility_hazard:
                person.has_reproduced = True
                children = rng.randint(0, 12)
                for _child in range(children):
                    newborns.append(_new_child(rng, person, person.country, person.generation + 1, stats))
            if not person.alive:
                continue
            # Migration is a periodic family movement, not a random country reassignment each year.
            if person.age >= 18 and rng.random() < migration_rate / 100 / 20:
                destination = rng.choice([c for c in COUNTRIES if c != person.country])
                person.country = destination
                migration_count += 1
                stats["migrations"] += 1
                event_counts["migration_to_" + destination] += 1
            person.age += 1
        people.extend(newborns)
        # Canon events are background timeline pressures, not guaranteed individual encounters.
        if rng.random() < canon_event_rate:
            event_counts["canon_world_event"] += 1
            stats["canon_world_events"] += 1
    alive = [p for p in people if p.alive]
    for person in alive:
        country_counts[person.country] += 1
    return {
        "year_end": start_year + years - 1,
        "population": len(people),
        "survivors": len(alive),
        "demigods": sum(p.demigod for p in alive),
        "supernatural": sum(p.supernatural for p in alive),
        "mortal": sum(not p.demigod and not p.supernatural for p in alive),
        "countries": dict(country_counts),
        "stats": dict(stats),
        "events": dict(event_counts),
        "migrations": migration_count,
        "quests": quest_count,
        "quest_deaths": quest_deaths,
        "monster_encounters": encounter_count,
    }


def run_batch(*, start_year: int = 1300, years: int = 100, families: int = 10,
              iterations: int = 100, migration_rate: float = 8.0, seed: int = 1300,
              canon_event_rate: float = 0.15) -> dict[str, Any]:
    iterations = max(1, min(10000, int(iterations)))
    years = max(1, min(730, int(years)))
    families = max(1, min(500, int(families)))
    results = [run_iteration(start_year=start_year, years=years, families=families,
        migration_rate=migration_rate, seed=seed + i, canon_event_rate=canon_event_rate)
        for i in range(iterations)]
    def mean(key):
        return round(sum(r[key] for r in results) / iterations, 2)
    totals = Counter()
    countries = Counter()
    for result in results:
        totals.update(result["stats"])
        countries.update(result["countries"])
    survivor_counts = sorted(r["survivors"] for r in results)
    def percentile(p):
        return survivor_counts[round((iterations - 1) * p)]
    extinction_count = sum(r["survivors"] == 0 for r in results)
    return {
        "settings": {"start_year": start_year, "years": years, "families": families,
                     "iterations": iterations, "migration_rate": migration_rate, "seed": seed},
        "averages": {"population": mean("population"), "survivors": mean("survivors"),
                     "demigods": mean("demigods"), "supernatural": mean("supernatural"),
                     "mortal": mean("mortal"), "migrations": mean("migrations"),
                     "quests": mean("quests"), "quest_deaths": mean("quest_deaths"),
                     "monster_encounters": mean("monster_encounters")},
        "distribution": {"min_survivors": survivor_counts[0], "p10_survivors": percentile(.10),
                         "median_survivors": percentile(.50), "p90_survivors": percentile(.90),
                         "max_survivors": survivor_counts[-1], "extinction_count": extinction_count,
                         "extinction_percent": round(100 * extinction_count / iterations, 2)},
        "country_population": {k: round(v / iterations, 2) for k, v in countries.items()},
        "event_totals": dict(totals),
        "sample": results[0],
        "notes": [
            "Simulation is sandbox-only and does not change a saved dynasty.",
            "The age-specific mortality curve is provisional, not the imported SeveralUDO Pre-1700 chart.",
            "The 3% demigod / 17% other-supernatural / 80% mortal ancestry split is the current V2.0 test baseline.",
            "Child count is uniformly sampled from 0–12 for each reproduction event.",
            "Migration uses a per-person annual hazard derived from the configured migration rate; destinations are currently an equal-weight country pool.",
            "Quest companions and prophecy triggers are tracked; companion injuries and prophecy consequences are not yet modeled.",
            "The canon-world-event counter is not yet a dated, book-specific event catalog.",
        ],
    }
