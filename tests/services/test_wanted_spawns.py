import datetime

import pytest

from pokemon_go_collection import pvp_ranks as pvp_ranks_m
from pokemon_go_collection.services import wanted_spawns as wanted_spawns_m
from pokemon_go_collection.sources import spawn_messages as spawn_messages_m

HUNDO = wanted_spawns_m.IvTarget.HUNDO
LITTLE_CUP = wanted_spawns_m.IvTarget.LITTLE_CUP
GREAT_LEAGUE = wanted_spawns_m.IvTarget.GREAT_LEAGUE
ULTRA_LEAGUE = wanted_spawns_m.IvTarget.ULTRA_LEAGUE
MALE = spawn_messages_m.Gender.MALE
FEMALE = spawn_messages_m.Gender.FEMALE

CATALOG = wanted_spawns_m.Catalog(
    entries=tuple(
        wanted_spawns_m.CatalogEntry(entry_id, dex_number, name)
        for entry_id, dex_number, name in (
            ("NIDORAN_FEMALE", 29, "Nidoran♀"),
            ("MR_MIME", 122, "Mr. Mime"),
            ("PORYGON", 137, "Porygon"),
            ("BELDUM", 374, "Beldum"),
            ("METANG", 375, "Metang"),
            ("METAGROSS", 376, "Metagross"),
            ("BURMY", 412, "Burmy"),
            ("BURMY_SANDY", 412, "Burmy (Sandy)"),
            ("SHELLOS", 422, "Shellos (East Sea)"),
            ("SHELLOS_WEST_SEA", 422, "Shellos (West Sea)"),
            ("GASTRODON", 423, "Gastrodon (East Sea)"),
            ("GASTRODON_WEST_SEA", 423, "Gastrodon (West Sea)"),
            ("PORYGON_Z", 474, "Porygon-Z"),
            ("DEWOTT", 502, "Dewott"),
            ("SAMUROTT", 503, "Samurott"),
            ("SAMUROTT_HISUIAN", 503, "Samurott (Hisuian)"),
            ("DARUMAKA", 554, "Darumaka"),
            ("DARUMAKA_GALARIAN", 554, "Darumaka (Galarian)"),
            ("DARMANITAN", 555, "Darmanitan"),
            (
                "DARMANITAN_GALARIAN_STANDARD",
                555,
                "Darmanitan (Galarian Standard)",
            ),
            ("FLABEBE", 669, "Flabébé (Red)"),
            ("OINKOLOGNE", 916, "Oinkologne"),
            ("OINKOLOGNE_FEMALE", 916, "Oinkologne (Female)"),
        )
    ),
    evolution_edges={
        "BELDUM": ["METANG"],
        "METANG": ["METAGROSS"],
        "SHELLOS": ["GASTRODON"],
        "SHELLOS_WEST_SEA": ["GASTRODON_WEST_SEA"],
        "DEWOTT": ["SAMUROTT"],
        "DARUMAKA": ["DARMANITAN"],
        "DARUMAKA_GALARIAN": ["DARMANITAN_GALARIAN_STANDARD"],
    },
)


def get_find_named_entries_test_data():
    test_cases = [
        {"id": "species", "name": "Beldum", "expected_output": ["BELDUM"]},
        {
            "id": "regional-form",
            "name": "Galarian Darumaka",
            "expected_output": ["DARUMAKA_GALARIAN"],
        },
        {
            "id": "base-form-when-no-form-is-told",
            "name": "Darumaka",
            "expected_output": ["DARUMAKA"],
        },
        {
            "id": "form-after-the-name",
            "name": "Burmy (Sandy Cloak)",
            "expected_output": ["BURMY_SANDY"],
        },
        {
            "id": "form-the-catalog-does-not-name",
            "name": "Burmy (Plant Cloak)",
            "expected_output": ["BURMY"],
        },
        {
            "id": "gender-form",
            "name": "Oinkologne Female",
            "expected_output": ["OINKOLOGNE_FEMALE"],
        },
        {
            "id": "gender-the-catalog-does-not-name",
            "name": "Oinkologne Male",
            "expected_output": ["OINKOLOGNE"],
        },
        {
            "id": "every-form-when-none-is-the-base",
            "name": "Shellos",
            "expected_output": ["SHELLOS", "SHELLOS_WEST_SEA"],
        },
        {
            "id": "name-starting-as-another",
            "name": "Porygon-Z",
            "expected_output": ["PORYGON_Z"],
        },
        {
            "id": "accents-and-punctuation",
            "name": "Flabebe",
            "expected_output": ["FLABEBE"],
        },
        {"id": "unknown", "name": "Missingno", "expected_output": []},
    ]

    return [
        pytest.param(
            test_case["name"], test_case["expected_output"], id=test_case["id"]
        )
        for test_case in test_cases
    ]


@pytest.mark.parametrize("name,expected_output", get_find_named_entries_test_data())
def test_find_named_entries(name, expected_output):
    entries = wanted_spawns_m.find_named_entries(name, CATALOG.entries)
    assert [entry.entry_id for entry in entries] == expected_output


def build_spawn(pokemon_name, dex_number, **fields):
    return spawn_messages_m.SpawnMessage(
        **{
            "message_id": "1",
            "channel_id": "2",
            "pokemon_name": pokemon_name,
            "dex_number": dex_number,
            "raw_iv": "15/15/15",
            "cp": 500,
            "level": 20,
            "gender": MALE,
            "location": "Paris",
            "post_time": datetime.datetime(2026, 12, 25, tzinfo=datetime.timezone.utc),
            "despawn_time": None,
            "coordinates_url": None,
            "donor_coordinates_url": None,
            "league_ranks": (),
            **fields,
        }
    )


def build_great_league_rank(pokemon_name, rank=1):
    return spawn_messages_m.LeagueRank(
        league=pvp_ranks_m.League.GREAT_LEAGUE,
        rank=rank,
        pokemon_name=pokemon_name,
        level=20,
        cp=1500,
    )


def get_match_spawn_test_data():
    darmanitan_spawn = build_spawn(
        "Galarian Darumaka",
        554,
        raw_iv="0/15/11",
        league_ranks=(build_great_league_rank("Darmanitan"),),
    )
    test_cases = [
        {
            "id": "hundo-of-the-spawn-and-of-its-evolutions",
            "spawn": build_spawn("Metang", 375),
            "wanted_spawns": [
                wanted_spawns_m.WantedSpawn("BELDUM", HUNDO),
                wanted_spawns_m.WantedSpawn("METANG", HUNDO),
                wanted_spawns_m.WantedSpawn("METAGROSS", HUNDO),
            ],
            "expected_output": [("METANG", HUNDO), ("METAGROSS", HUNDO)],
        },
        {
            "id": "not-a-hundo",
            "spawn": build_spawn("Beldum", 374, raw_iv="15/15/14"),
            "wanted_spawns": [wanted_spawns_m.WantedSpawn("METAGROSS", HUNDO)],
            "expected_output": [],
        },
        {
            "id": "inactive",
            "spawn": build_spawn("Beldum", 374),
            "wanted_spawns": [
                wanted_spawns_m.WantedSpawn("BELDUM", HUNDO, is_active=False)
            ],
            "expected_output": [],
        },
        {
            "id": "form-of-a-ranked-evolution-told-by-the-spawn",
            "spawn": darmanitan_spawn,
            "wanted_spawns": [
                wanted_spawns_m.WantedSpawn("DARMANITAN", GREAT_LEAGUE),
                wanted_spawns_m.WantedSpawn(
                    "DARMANITAN_GALARIAN_STANDARD", GREAT_LEAGUE
                ),
            ],
            "expected_output": [("DARMANITAN_GALARIAN_STANDARD", GREAT_LEAGUE)],
        },
        {
            "id": "rank-is-for-its-league-and-pokemon-alone",
            "spawn": darmanitan_spawn,
            "wanted_spawns": [
                wanted_spawns_m.WantedSpawn(
                    "DARMANITAN_GALARIAN_STANDARD", ULTRA_LEAGUE
                ),
                wanted_spawns_m.WantedSpawn("DARUMAKA_GALARIAN", GREAT_LEAGUE),
            ],
            "expected_output": [],
        },
        {
            "id": "lower-rank",
            "spawn": build_spawn(
                "Beldum",
                374,
                raw_iv="0/15/14",
                league_ranks=(build_great_league_rank("Metang", rank=2),),
            ),
            "wanted_spawns": [wanted_spawns_m.WantedSpawn("METANG", GREAT_LEAGUE)],
            "expected_output": [],
        },
        {
            "id": "evolution-missing-from-the-catalog",
            "spawn": build_spawn(
                "Porygon",
                137,
                raw_iv="0/15/14",
                league_ranks=(build_great_league_rank("Porygon-Z"),),
            ),
            "wanted_spawns": [wanted_spawns_m.WantedSpawn("PORYGON_Z", GREAT_LEAGUE)],
            "expected_output": [("PORYGON_Z", GREAT_LEAGUE)],
        },
        {
            "id": "form-told-but-missing-from-the-evolutions",
            "spawn": build_spawn(
                "Dewott",
                502,
                raw_iv="0/15/13",
                league_ranks=(build_great_league_rank("Hisuian Samurott"),),
            ),
            "wanted_spawns": [
                wanted_spawns_m.WantedSpawn("SAMUROTT", GREAT_LEAGUE),
                wanted_spawns_m.WantedSpawn("SAMUROTT_HISUIAN", GREAT_LEAGUE),
            ],
            "expected_output": [("SAMUROTT_HISUIAN", GREAT_LEAGUE)],
        },
        {
            "id": "form-not-told-may-be-any",
            "spawn": build_spawn("Shellos", 422),
            "wanted_spawns": [wanted_spawns_m.WantedSpawn("GASTRODON_WEST_SEA", HUNDO)],
            "expected_output": [("GASTRODON_WEST_SEA", HUNDO)],
        },
        {
            "id": "name-unknown-but-not-its-number",
            "spawn": build_spawn("Nidoran F", 29),
            "wanted_spawns": [wanted_spawns_m.WantedSpawn("NIDORAN_FEMALE", HUNDO)],
            "expected_output": [("NIDORAN_FEMALE", HUNDO)],
        },
        {
            "id": "filters-met",
            "spawn": build_spawn("Beldum", 374),
            "wanted_spawns": [
                wanted_spawns_m.WantedSpawn("BELDUM", HUNDO, min_level=20, gender=MALE)
            ],
            "expected_output": [("BELDUM", HUNDO)],
        },
        {
            "id": "level-too-low",
            "spawn": build_spawn("Beldum", 374),
            "wanted_spawns": [
                wanted_spawns_m.WantedSpawn("BELDUM", HUNDO, min_level=21)
            ],
            "expected_output": [],
        },
        {
            "id": "other-gender",
            "spawn": build_spawn("Beldum", 374),
            "wanted_spawns": [
                wanted_spawns_m.WantedSpawn("BELDUM", HUNDO, gender=FEMALE)
            ],
            "expected_output": [],
        },
    ]

    return [
        pytest.param(
            test_case["spawn"],
            test_case["wanted_spawns"],
            test_case["expected_output"],
            id=test_case["id"],
        )
        for test_case in test_cases
    ]


@pytest.mark.parametrize(
    "spawn,wanted_spawns,expected_output", get_match_spawn_test_data()
)
def test_match_spawn(spawn, wanted_spawns, expected_output):
    matches = wanted_spawns_m.match_spawn(
        spawn,
        CATALOG,
        {
            (wanted_spawn.entry_id, wanted_spawn.iv_target): wanted_spawn
            for wanted_spawn in wanted_spawns
        },
    )
    assert [
        (match.entry.entry_id, match.iv_target) for match in matches
    ] == expected_output


def test_find_line_iv_targets_keeps_the_little_cup_to_first_stages():
    pairs = wanted_spawns_m.find_line_iv_targets(
        CATALOG, {"BELDUM", "METANG", "PORYGON"}
    )
    assert [(entry.entry_id, iv_target) for entry, iv_target in pairs] == [
        ("PORYGON", HUNDO),
        ("PORYGON", GREAT_LEAGUE),
        ("PORYGON", ULTRA_LEAGUE),
        ("BELDUM", HUNDO),
        ("BELDUM", LITTLE_CUP),
        ("BELDUM", GREAT_LEAGUE),
        ("BELDUM", ULTRA_LEAGUE),
        ("METANG", HUNDO),
        ("METANG", GREAT_LEAGUE),
        ("METANG", ULTRA_LEAGUE),
    ]
