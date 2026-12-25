import datetime
import textwrap
from contextlib import nullcontext as does_not_raise

import pytest

from pokemon_go_collection import pvp_ranks as pvp_ranks_m
from pokemon_go_collection.sources import pokedex100 as pokedex100_m
from pokemon_go_collection.sources import spawn_messages as spawn_messages_m

DONOR_EMBED = {
    "type": "rich",
    "title": "Click for Donor coord",
    "url": "https://coord.pokedex100.com/v.donor",
}
COMMUNITY_EMBED = {
    "type": "rich",
    "description": (
        "[Click for Coords](https://coord.pokedex100.com/f.community) | "
        "[Donor](https://coord.pokedex100.com/v.donor) | "
        "[Support Us](https://www.patreon.com/pokedex100)"
    ),
}


def build_message(content, embed):
    return {
        "id": "1586046039360540743",
        "channel_id": "283442329509953537",
        "content": textwrap.dedent(content).strip("\n"),
        "timestamp": "2026-12-25T15:40:00.000Z",
        "embeds": [embed],
    }


def build_time(minute, second=0):
    return datetime.datetime(
        2026, 12, 25, 15, minute, second, tzinfo=datetime.timezone.utc
    )


def build_spawn_message(**fields):
    """Build a spawn message of the PvP channel, with the given fields."""
    return spawn_messages_m.SpawnMessage(
        **{
            "message_id": "1586046039360540743",
            "channel_id": "283442329509953537",
            "coordinates_url": "https://coord.pokedex100.com/f.community",
            "donor_coordinates_url": "https://coord.pokedex100.com/v.donor",
            "post_time": build_time(40),
            "league_ranks": (),
            **fields,
        }
    )


def get_parse_spawn_message_test_data():
    male = spawn_messages_m.Gender.MALE
    female = spawn_messages_m.Gender.FEMALE
    little_cup = pvp_ranks_m.League.LITTLE_CUP
    great_league = pvp_ranks_m.League.GREAT_LEAGUE
    ultra_league = pvp_ranks_m.League.ULTRA_LEAGUE
    test_cases = [
        {
            "id": "hundo-with-donor-link-alone",
            "message": build_message(
                ":flag_us: ***Drowzee*** <a:96:396694938160726036><a:shiny:622469442395439135> IV100 (A15/D15/S15) **CP266** **L9** ♀ (DSP in 14m) - *San Francisco, California*",
                DONOR_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Drowzee",
                dex_number=96,
                raw_iv="15/15/15",
                cp=266,
                level=9,
                gender=female,
                location="San Francisco, California",
                despawn_time=build_time(54),
                coordinates_url=None,
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "seconds-and-local-time",
            "message": build_message(
                ":flag_us: ***Delibird*** <a:225:396699694090289172><a:shiny:622469442395439135> IV100 (A15/D15/S15) **CP656** **L21** ♂ (DSP in 11m12s) - *Cienega, Los Angeles* - **Local time: 07:40**",
                DONOR_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Delibird",
                dex_number=225,
                raw_iv="15/15/15",
                cp=656,
                level=21,
                gender=male,
                location="Cienega, Los Angeles",
                despawn_time=build_time(51, second=12),
                coordinates_url=None,
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "genderless-without-released-shiny",
            "message": build_message(
                ":flag_us: ***Cryogonal*** <a:615:622738393192988673> IV100 (A15/D15/S15) **CP1918** **L24** (DSP in 16m09s) - *Lakewood, California* - **Local time: 07:40**",
                DONOR_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Cryogonal",
                dex_number=615,
                raw_iv="15/15/15",
                cp=1918,
                level=24,
                gender=None,
                location="Lakewood, California",
                despawn_time=build_time(56, second=9),
                coordinates_url=None,
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "size-and-hyphenated-location",
            "message": build_message(
                ":flag_fr: ***Cubone*** <a:104:396695202900738049> IV100 (A15/D15/S15) **CP320** **L11** ♀ HXXS/WXL (DSP in 6m) - *Saint-Agnan-En-Vercors, Die*",
                DONOR_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Cubone",
                dex_number=104,
                raw_iv="15/15/15",
                cp=320,
                level=11,
                gender=female,
                location="Saint-Agnan-En-Vercors, Die",
                despawn_time=build_time(46),
                coordinates_url=None,
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "form-in-name-and-sprite-without-time-left",
            "message": build_message(
                ":flag_hk: **Burmy** Sandy  <a:412_sandy:501699834714259456><a:shiny:622469442395439135>  IV100 (A15/D15/S15) **CP293** **L21** ♂ - *Yau Tsim Mong District*",
                DONOR_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Burmy Sandy",
                dex_number=412,
                raw_iv="15/15/15",
                cp=293,
                level=21,
                gender=male,
                location="Yau Tsim Mong District",
                despawn_time=None,
                coordinates_url=None,
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "regional-form-with-a-letter-after-the-sprite-number",
            "message": build_message(
                """
                :flag_fr: ***Paldean Wooper*** <:194p:1146770314781540372> IV100 (A15/D15/S15) **CP238** **L13** ♀ (DSP in 15m38s) - *L'Aubinette, Montmerac* - Local time: 17:26
                """,
                DONOR_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Paldean Wooper",
                dex_number=194,
                raw_iv="15/15/15",
                cp=238,
                level=13,
                gender=spawn_messages_m.Gender.FEMALE,
                location="L'Aubinette, Montmerac",
                despawn_time=build_time(55, second=38),
                coordinates_url=None,
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "rank-of-an-evolution-with-static-sprite",
            "message": build_message(
                """
                :flag_gb: ***Nymble*** <:919:1146770446373617775> IV75 (A4/D15/S15) **CP434** **L29** ♀ (DSP in 19m) - *Somers Town, London*
                **Ultra League Rank 1**
                Evolution: **Lokix L50.5 CP2499** \n\
                Cost: Stardust 410000, Candy 190, Candy XL 296
                """,
                COMMUNITY_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Nymble",
                dex_number=919,
                raw_iv="4/15/15",
                cp=434,
                level=29,
                gender=female,
                location="Somers Town, London",
                despawn_time=build_time(59),
                league_ranks=(
                    spawn_messages_m.LeagueRank(
                        ultra_league, rank=1, pokemon_name="Lokix", level=50.5, cp=2499
                    ),
                ),
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "rank-of-the-spawned-pokemon-itself",
            "message": build_message(
                """
                :flag_us: ***Galarian Darumaka*** <a:g_554:879763000360337408><a:shiny:622469442395439135> IV68 (A2/D15/S14) **CP299** **L8** ♀ HXL/WXXL (DSP in 13m) - *Near Northwest, Harris County*
                **Great League Rank 1**
                Evolution: ** L50.0 CP1500** \n\
                Cost: Stardust 513600, Candy 290, Candy XL 296
                """,
                COMMUNITY_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Galarian Darumaka",
                dex_number=554,
                raw_iv="2/15/14",
                cp=299,
                level=8,
                gender=female,
                location="Near Northwest, Harris County",
                despawn_time=build_time(53),
                league_ranks=(
                    spawn_messages_m.LeagueRank(
                        great_league,
                        rank=1,
                        pokemon_name="Galarian Darumaka",
                        level=50,
                        cp=1500,
                    ),
                ),
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "ranks-of-several-evolutions",
            "message": build_message(
                """
                :flag_sg: **Eevee** <a:133:396695195187283978><a:shiny:622469442395439135> IV68 (A1/D15/S15) **CP156** **L6** ♂ (DSP in 10m) - *Alexandra, Southwest*
                **Ultra League Rank 1**
                Evolution: **Flareon L31.0 CP2498** \n\
                Cost: Stardust 126400, Candy 120, Candy XL 0
                **Great League Rank 1**
                Evolution: **Vaporeon L18.0 CP1500** \n\
                Cost: Stardust 32000, Candy 38, Candy XL 0
                """,
                COMMUNITY_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Eevee",
                dex_number=133,
                raw_iv="1/15/15",
                cp=156,
                level=6,
                gender=male,
                location="Alexandra, Southwest",
                despawn_time=build_time(50),
                league_ranks=(
                    spawn_messages_m.LeagueRank(
                        ultra_league, rank=1, pokemon_name="Flareon", level=31, cp=2498
                    ),
                    spawn_messages_m.LeagueRank(
                        great_league, rank=1, pokemon_name="Vaporeon", level=18, cp=1500
                    ),
                ),
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "little-cup-rank-on-one-line",
            "message": build_message(
                """
                :flag_us: **Spearow** <a:21:396694659566665739> IV64 (A0/D15/S14) **CP380** **L19** ♀ (DSP in 10m) - *Lakeland, Montgomery County*
                **Little Cup Rank 1** L25.0 CP500 \n\
                Cost: Stardust 36000, Candy 32, Candy XL 0
                **Great League Rank 1**
                Evolution: **Fearow L28.5 CP1498** \n\
                Cost: Stardust 65500, Candy 58, Candy XL 0
                """,
                COMMUNITY_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Spearow",
                dex_number=21,
                raw_iv="0/15/14",
                cp=380,
                level=19,
                gender=female,
                location="Lakeland, Montgomery County",
                despawn_time=build_time(50),
                league_ranks=(
                    spawn_messages_m.LeagueRank(
                        little_cup, rank=1, pokemon_name="Spearow", level=25, cp=500
                    ),
                    spawn_messages_m.LeagueRank(
                        great_league, rank=1, pokemon_name="Fearow", level=28.5, cp=1498
                    ),
                ),
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "little-cup-titled-as-a-league",
            "message": build_message(
                """
                    :flag_us: ***Panpour*** <a:515:622083810913419265><a:shiny:622469442395439135> IV64 (A0/D14/S15) **CP309** **L13** ♂ (DSP in 17m) - *Warner Robins, Georgia*
                    **Little cup League Rank 1**
                    Evolution:  L21.0 CP499
                    Cost: Stardust 32800, Candy 32, Candy XL 0
                    **Great League Rank 1**
                    Evolution: Simipour L24.0 CP1497
                    Cost: Stardust 51800, Candy 50, Candy XL 0
                """,
                COMMUNITY_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Panpour",
                dex_number=515,
                raw_iv="0/14/15",
                cp=309,
                level=13,
                gender=spawn_messages_m.Gender.MALE,
                location="Warner Robins, Georgia",
                despawn_time=build_time(57),
                league_ranks=(
                    spawn_messages_m.LeagueRank(
                        little_cup, rank=1, pokemon_name="Panpour", level=21, cp=499
                    ),
                    spawn_messages_m.LeagueRank(
                        great_league, rank=1, pokemon_name="Simipour", level=24, cp=1497
                    ),
                ),
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "ranked-names-with-digits-hyphens-and-parentheses",
            "message": build_message(
                """
                :flag_ca: **Porygon2** <a:137:396695203118841866> IV60 (A0/D12/S15) **CP162** **L4** (DSP in 09m)- *Ville-Marie, Montreal*
                **Great League Rank 1**
                Evolution: **Porygon2 L21.0 CP1500** \n\
                Cost: Stardust 48400, Candy 54, Candy XL 0
                **Great League Rank 3**
                Evolution: **Porygon-Z L17.0 CP1500** \n\
                Cost: Stardust 19200, Candy 24, Candy XL 0
                **Great League Rank 1**
                Evolution: **Wormadam (Plant Cloak) L35.5 CP1500** \n\
                Cost: Stardust 89000, Candy 90, Candy XL 0
                """,
                COMMUNITY_EMBED,
            ),
            "expected_output": build_spawn_message(
                pokemon_name="Porygon2",
                dex_number=137,
                raw_iv="0/12/15",
                cp=162,
                level=4,
                gender=None,
                location="Ville-Marie, Montreal",
                despawn_time=build_time(49),
                league_ranks=(
                    spawn_messages_m.LeagueRank(
                        great_league, rank=1, pokemon_name="Porygon2", level=21, cp=1500
                    ),
                    spawn_messages_m.LeagueRank(
                        great_league,
                        rank=3,
                        pokemon_name="Porygon-Z",
                        level=17,
                        cp=1500,
                    ),
                    spawn_messages_m.LeagueRank(
                        great_league,
                        rank=1,
                        pokemon_name="Wormadam (Plant Cloak)",
                        level=35.5,
                        cp=1500,
                    ),
                ),
            ),
            "expectation": does_not_raise(),
        },
        {
            "id": "other-message-raises",
            "message": build_message("Welcome to the server!", DONOR_EMBED),
            "expected_output": None,
            "expectation": pytest.raises(spawn_messages_m.SpawnMessageFormatError),
        },
        {
            "id": "unreadable-rank-raises",
            "message": build_message(
                """
                :flag_us: ***Snorunt*** <a:361:396708403449430028> IV66 (A0/D15/S15) **CP438** **L20** ♀ (DSP in 9m) - *Madera County*
                **Great League Rank 1**
                Evolution: **Froslass**
                """,
                COMMUNITY_EMBED,
            ),
            "expected_output": None,
            "expectation": pytest.raises(spawn_messages_m.SpawnMessageFormatError),
        },
        {
            "id": "unknown-league-raises",
            "message": build_message(
                """
                :flag_us: ***Snorunt*** <a:361:396708403449430028> IV66 (A0/D15/S15) **CP438** **L20** ♀ (DSP in 9m) - *Madera County*
                **Master League Rank 1**
                Evolution: **Froslass L50.0 CP2500**
                """,
                COMMUNITY_EMBED,
            ),
            "expected_output": None,
            "expectation": pytest.raises(spawn_messages_m.SpawnMessageFormatError),
        },
    ]

    return [
        pytest.param(
            test_case["message"],
            test_case["expected_output"],
            test_case["expectation"],
            id=test_case["id"],
        )
        for test_case in test_cases
    ]


@pytest.mark.parametrize(
    "message,expected_output,expectation", get_parse_spawn_message_test_data()
)
def test_parse_spawn_message(message, expected_output, expectation):
    with expectation:
        actual_output = pokedex100_m.parse_spawn_message(message)
        assert actual_output == expected_output
