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


def test_find_line_iv_targets_offers_every_target_for_the_whole_line():
    pairs = wanted_spawns_m.find_line_iv_targets(CATALOG, {"BELDUM", "METANG"})
    assert [(entry.entry_id, iv_target) for entry, iv_target in pairs] == [
        ("BELDUM", HUNDO),
        ("BELDUM", LITTLE_CUP),
        ("BELDUM", GREAT_LEAGUE),
        ("BELDUM", ULTRA_LEAGUE),
        ("METANG", HUNDO),
        ("METANG", LITTLE_CUP),
        ("METANG", GREAT_LEAGUE),
        ("METANG", ULTRA_LEAGUE),
    ]


def get_find_first_ranks_test_data():
    any_scope = wanted_spawns_m.RankScope.ANY
    without_best_buddy = wanted_spawns_m.RankScope.WITHOUT_BEST_BUDDY
    best_buddy = wanted_spawns_m.RankScope.BEST_BUDDY
    froslass_base_stats = (171, 150, 172)
    serperior_base_stats = (161, 204, 181)
    test_cases = [
        {
            "id": "with-and-without-best-buddy",
            "base_stats": froslass_base_stats,
            "iv_target": GREAT_LEAGUE,
            "raw_iv": "0/15/15",
            "level": 20,
            "expected_output": [(any_scope, 28, 1500)],
        },
        {
            "id": "without-best-buddy-only",
            "base_stats": serperior_base_stats,
            "iv_target": ULTRA_LEAGUE,
            "raw_iv": "10/14/15",
            "level": 17,
            "expected_output": [(without_best_buddy, 50, 2495)],
        },
        {
            "id": "as-best-buddy-only",
            "base_stats": serperior_base_stats,
            "iv_target": ULTRA_LEAGUE,
            "raw_iv": "8/14/15",
            "level": 17,
            "expected_output": [(best_buddy, 51, 2496)],
        },
        {
            "id": "at-a-different-level-as-best-buddy",
            "base_stats": (60, 60, 100),
            "iv_target": GREAT_LEAGUE,
            "raw_iv": "15/15/15",
            "level": 17,
            "expected_output": [(without_best_buddy, 50, 491), (best_buddy, 51, 497)],
        },
        {
            "id": "not-rank-1",
            "base_stats": froslass_base_stats,
            "iv_target": GREAT_LEAGUE,
            "raw_iv": "0/15/14",
            "level": 20,
            "expected_output": [],
        },
        {
            "id": "spawn-above-the-level-of-the-rank",
            "base_stats": froslass_base_stats,
            "iv_target": GREAT_LEAGUE,
            "raw_iv": "0/15/15",
            "level": 29,
            "expected_output": [],
        },
        {
            "id": "base-stats-unknown",
            "base_stats": None,
            "iv_target": GREAT_LEAGUE,
            "raw_iv": "0/15/15",
            "level": 20,
            "expected_output": [],
        },
    ]

    return [
        pytest.param(
            test_case["base_stats"],
            test_case["iv_target"],
            test_case["raw_iv"],
            test_case["level"],
            test_case["expected_output"],
            id=test_case["id"],
        )
        for test_case in test_cases
    ]


@pytest.mark.parametrize(
    "base_stats,iv_target,raw_iv,level,expected_output",
    get_find_first_ranks_test_data(),
)
def test_find_first_ranks(
    cp_multipliers, base_stats, iv_target, raw_iv, level, expected_output
):
    first_ranks = wanted_spawns_m.find_first_ranks(
        build_spawn("Snorunt", 361, raw_iv=raw_iv, level=level),
        base_stats,
        tuple(cp_multipliers.items()),
        iv_target,
    )
    assert [
        (first_rank.scope, first_rank.level, first_rank.cp)
        for first_rank in first_ranks
    ] == expected_output


def test_match_spawn_finds_a_rank_1_without_an_announcement(cp_multipliers):
    catalog = wanted_spawns_m.Catalog(
        (
            wanted_spawns_m.CatalogEntry("SNORUNT", 361, "Snorunt"),
            wanted_spawns_m.CatalogEntry(
                "FROSLASS", 478, "Froslass", base_stats=(171, 150, 172)
            ),
        ),
        {"SNORUNT": ["FROSLASS"]},
        cp_multipliers=tuple(cp_multipliers.items()),
    )
    matches = wanted_spawns_m.match_spawn(
        build_spawn("Snorunt", 361, raw_iv="0/15/15"),
        catalog,
        build_wanted_spawns("FROSLASS"),
    )
    assert [match.iv_target for match in matches] == [GREAT_LEAGUE]


def build_wanted_spawns(entry_id):
    """Return the wanted list holding every IV target of an entry."""
    return {
        (entry_id, iv_target): wanted_spawns_m.WantedSpawn(entry_id, iv_target)
        for iv_target in wanted_spawns_m.IvTarget
    }


def test_match_spawn_keeps_a_hundo_to_the_hundo_items(cp_multipliers):
    matches = wanted_spawns_m.match_spawn(
        build_spawn("Sunkern", 191),
        build_weak_catalog(cp_multipliers),
        build_wanted_spawns("SUNKERN"),
    )
    assert [match.iv_target for match in matches] == [HUNDO]


def build_weak_catalog(cp_multipliers):
    """Return a catalog whose one Pokémon reaches the Little Cup's CP cap alone."""
    return wanted_spawns_m.Catalog(
        (
            wanted_spawns_m.CatalogEntry(
                "SUNKERN", 191, "Sunkern", base_stats=(75, 75, 120)
            ),
        ),
        {},
        cp_multipliers=tuple(cp_multipliers.items()),
    )


def test_find_line_iv_targets_leaves_out_the_leagues_whose_rank_1_is_the_hundo(
    cp_multipliers,
):
    pairs = wanted_spawns_m.find_line_iv_targets(
        build_weak_catalog(cp_multipliers), {"SUNKERN"}
    )
    assert [iv_target for _, iv_target in pairs] == [HUNDO, LITTLE_CUP]


@pytest.mark.parametrize(
    "pokemon_name,dex_number,expected_output",
    [
        pytest.param("Shellos", 422, False, id="form-not-told"),
        pytest.param("Shellos (West Sea)", 422, True, id="form-told"),
        pytest.param("Darumaka", 554, True, id="base-form"),
    ],
)
def test_match_spawn_tells_whether_the_form_is_known(
    pokemon_name, dex_number, expected_output
):
    wanted_spawns = {
        **build_wanted_spawns("SHELLOS_WEST_SEA"),
        **build_wanted_spawns("DARUMAKA"),
    }
    (match,) = wanted_spawns_m.match_spawn(
        build_spawn(pokemon_name, dex_number), CATALOG, wanted_spawns
    )
    assert match.is_form_known == expected_output
