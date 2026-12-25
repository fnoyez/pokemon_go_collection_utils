import pytest

from pokemon_go_collection import ui_discord_watch as ui_discord_watch_m
from pokemon_go_collection.services import wanted_spawns as wanted_spawns_m
from pokemon_go_collection.sources import spawn_messages as spawn_messages_m

HUNDO = wanted_spawns_m.IvTarget.HUNDO


def get_apply_row_changes_test_data():
    paused_spawn = wanted_spawns_m.WantedSpawn(
        "BELDUM", HUNDO, is_active=False, min_level=20
    )
    test_cases = [
        {
            "id": "ticked",
            "wanted_spawn": None,
            "changes": {"is_wanted": True},
            "expected_output": wanted_spawns_m.WantedSpawn("BELDUM", HUNDO),
        },
        {
            "id": "unticked",
            "wanted_spawn": paused_spawn,
            "changes": {"is_wanted": False},
            "expected_output": None,
        },
        {
            "id": "filter-of-one-not-wanted-yet",
            "wanted_spawn": None,
            "changes": {"min_level": 30, "gender": "♀"},
            "expected_output": wanted_spawns_m.WantedSpawn(
                "BELDUM",
                HUNDO,
                min_level=30,
                gender=spawn_messages_m.Gender.FEMALE,
            ),
        },
        {
            "id": "activated-with-its-filter-kept",
            "wanted_spawn": paused_spawn,
            "changes": {"is_active": True},
            "expected_output": wanted_spawns_m.WantedSpawn(
                "BELDUM", HUNDO, min_level=20
            ),
        },
        {
            "id": "filter-cleared",
            "wanted_spawn": paused_spawn,
            "changes": {"min_level": None},
            "expected_output": wanted_spawns_m.WantedSpawn(
                "BELDUM", HUNDO, is_active=False
            ),
        },
    ]

    return [
        pytest.param(
            test_case["wanted_spawn"],
            test_case["changes"],
            test_case["expected_output"],
            id=test_case["id"],
        )
        for test_case in test_cases
    ]


@pytest.mark.parametrize(
    "wanted_spawn,changes,expected_output", get_apply_row_changes_test_data()
)
def test_apply_row_changes(wanted_spawn, changes, expected_output):
    assert (
        ui_discord_watch_m.apply_row_changes(wanted_spawn, "BELDUM", HUNDO, changes)
        == expected_output
    )
