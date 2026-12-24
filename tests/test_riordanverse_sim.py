from app.riordanverse_sim import run_batch, run_iteration


def test_batch_is_reproducible_for_same_seed():
    first = run_batch(start_year=1300, years=20, families=2, iterations=3, seed=44)
    second = run_batch(start_year=1300, years=20, families=2, iterations=3, seed=44)
    assert first == second


def test_batch_reports_iteration_settings_and_population_categories():
    result = run_batch(start_year=1300, years=5, families=2, iterations=2, seed=1)
    assert result["settings"]["iterations"] == 2
    assert result["averages"]["population"] >= result["averages"]["survivors"]
    assert result["averages"]["demigods"] + result["averages"]["supernatural"] + result["averages"]["mortal"] >= 0


def test_iteration_starts_initial_population_in_england():
    result = run_iteration(start_year=1300, years=1, families=3, migration_rate=0, seed=2)
    assert result["population"] == 6
    assert set(result["countries"]).issubset({"England"})
