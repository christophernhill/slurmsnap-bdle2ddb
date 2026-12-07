"""Every recipe of the handover document runs on an empty store: every name in it exists."""

from __future__ import annotations

import duckdb
import pytest

from slurmsnap_ingest.store.migrate import apply_migrations
from slurmsnap_ingest.store.recipes import RECIPES


@pytest.mark.parametrize("recipe", RECIPES, ids=[r.name for r in RECIPES])
def test_every_recipe_runs_on_an_empty_migrated_store(recipe):
    connection = duckdb.connect(":memory:")
    apply_migrations(connection)
    rows = connection.execute(recipe.sql).fetchall()
    # the catalog is filled by the migrations; every other recipe reads data and finds none
    assert rows == [] or recipe.name == "catalog_at_run_time"


def test_recipe_names_are_unique_and_every_recipe_says_what_it_shows():
    assert len({r.name for r in RECIPES}) == len(RECIPES)
    for recipe in RECIPES:
        assert recipe.question.endswith("?"), recipe.name
        assert recipe.shows, recipe.name
