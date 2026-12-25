"""The spawn messages of the Pokedex100 Discord server.

Its bots post one message per spawn, the same way in every channel: a line
describing the spawn, followed, in the PvP channels, by the ranks its IVs reach
in the leagues, for itself or for one of its evolutions. The links to the
coordinates are in the message's embed.
"""

import dataclasses
import datetime
import enum
import re

from pokemon_go_collection import pvp_ranks as pvp_ranks_m

_LEAGUES = {
    "Little Cup": pvp_ranks_m.League.LITTLE_CUP,
    "Great League": pvp_ranks_m.League.GREAT_LEAGUE,
    "Ultra League": pvp_ranks_m.League.ULTRA_LEAGUE,
}

# The patterns below apply to a text whose `*`, which Discord formats it by,
# are removed.
_SPAWN_PATTERN = re.compile(
    r"""
    ^(?::\w+:\s+)?                             # The flag of the country
    (?P<name>\S.*?)\s*
    <a?:(?P<sprite_name>\w+):\d+>              # The sprite of the Pokémon
    (?:<a?:shiny:\d+>)?                        # Its shiny is released
    \s+IV\d+\s+\(A(?P<attack_iv>\d+)/D(?P<defense_iv>\d+)/S(?P<stamina_iv>\d+)\)
    \s+CP(?P<cp>\d+)
    \s+L(?P<level>\d+)
    \s*(?P<gender>[♂♀])?
    (?P<details>.*)$                           # Size, time left, location
    """,
    re.VERBOSE,
)
# A sprite is named by the Pokédex number, with an affix for some forms: `96`,
# `07`, `g_554` for a Galarian form, `412_sandy`.
_DEX_NUMBER_PATTERN = re.compile(r"(?:^|_)(\d+)(?:_|$)")
_TIME_LEFT_PATTERN = re.compile(
    r"\(DSP in (?:(?P<hours>\d+)h)?(?:(?P<minutes>\d+)m)?(?:(?P<seconds>\d+)s)?\)"
)
_LOCATION_PATTERN = re.compile(
    r"(?:^|[\s)])-\s+(?P<location>.+?)(?:\s+-\s+Local time:.*)?$"
)
_RANK_TITLE_PATTERN = re.compile(r"\bRank \d+")
# The name is empty when the rank is that of the spawned Pokémon itself.
_RANK_PATTERN = re.compile(
    r"""
    ^(?P<league>\w+\ \w+)\ Rank\ (?P<rank>\d+)\s*
    (?:Evolution:)?[ ]*
    (?P<name>.*?)\s*
    L(?P<level>\d+(?:\.\d+)?)\s+CP(?P<cp>\d+)
    """,
    re.VERBOSE | re.MULTILINE,
)
_LINK_PATTERN = re.compile(r"\[(?P<label>[^]]+)\]\((?P<url>[^)]+)\)")


class SpawnMessageFormatError(ValueError):
    """A message does not have the format of a spawn message."""


class Gender(enum.Enum):
    """A gender, valued by its symbol in the messages."""

    MALE = "♂"
    FEMALE = "♀"


@dataclasses.dataclass(frozen=True)
class LeagueRank:
    """The rank of the spawn's IVs in a league, for itself or an evolution of it."""

    league: pvp_ranks_m.League
    rank: int
    # The Pokémon ranked, as the message names it. A regional form may be named
    # by its species alone: `Darmanitan`, for a Galarian Darumaka.
    pokemon_name: str
    # The level and CP the ranked Pokémon is to be powered up to.
    level: float
    cp: int


@dataclasses.dataclass(frozen=True)
class SpawnMessage:
    message_id: str
    channel_id: str
    pokemon_name: str
    dex_number: int
    raw_iv: str
    cp: int
    level: int
    # None for a genderless Pokémon.
    gender: Gender | None
    location: str
    # None when the message does not tell the time left.
    despawn_time: datetime.datetime | None
    # The link open to every member, and the one for the server's donors. A
    # channel may give the latter alone.
    coordinates_url: str | None
    donor_coordinates_url: str | None
    # Empty outside the PvP channels.
    league_ranks: tuple[LeagueRank, ...]


def parse_spawn_message(message):
    """Return the spawn a message, as Discord gives it, describes.

    Raises SpawnMessageFormatError when it does not describe one.
    """
    text = message["content"].replace("*", "").strip()
    spawn_line = text.partition("\n")[0]
    spawn_match = _SPAWN_PATTERN.match(spawn_line)
    if spawn_match is None:
        raise SpawnMessageFormatError(f"Not a spawn: {spawn_line!r}")
    dex_number_match = _DEX_NUMBER_PATTERN.search(spawn_match["sprite_name"])
    location_match = _LOCATION_PATTERN.search(spawn_match["details"])
    if dex_number_match is None or location_match is None:
        raise SpawnMessageFormatError(f"Incomplete spawn: {spawn_line!r}")

    pokemon_name = " ".join(spawn_match["name"].split())
    ivs = (
        spawn_match["attack_iv"],
        spawn_match["defense_iv"],
        spawn_match["stamina_iv"],
    )
    gender_symbol = spawn_match["gender"]
    coordinates_url, donor_coordinates_url = _find_coordinates_urls(message["embeds"])
    return SpawnMessage(
        message_id=message["id"],
        channel_id=message["channel_id"],
        pokemon_name=pokemon_name,
        dex_number=int(dex_number_match[1]),
        raw_iv="/".join(ivs),
        cp=int(spawn_match["cp"]),
        level=int(spawn_match["level"]),
        gender=None if gender_symbol is None else Gender(gender_symbol),
        location=location_match["location"],
        despawn_time=_compute_despawn_time(
            message["timestamp"], spawn_match["details"]
        ),
        coordinates_url=coordinates_url,
        donor_coordinates_url=donor_coordinates_url,
        league_ranks=_parse_league_ranks(pokemon_name, text),
    )


def _find_coordinates_urls(embeds):
    """Return the link open to every member and the donors' one, each None if absent."""
    links = []
    for embed in embeds:
        if "url" in embed and "title" in embed:
            links.append((embed["title"], embed["url"]))
        links.extend(_LINK_PATTERN.findall(embed.get("description") or ""))

    coordinates_url = None
    donor_coordinates_url = None
    for label, url in links:
        if "donor" in label.lower():
            donor_coordinates_url = url
        elif "coord" in label.lower():
            coordinates_url = url
    return coordinates_url, donor_coordinates_url


def _compute_despawn_time(timestamp, details):
    """Return when a spawn posted at `timestamp` despawns, or None if not told."""
    match = _TIME_LEFT_PATTERN.search(details)
    if match is None:
        return None
    time_left_duration = datetime.timedelta(
        **{unit: int(value) for unit, value in match.groupdict(default="0").items()}
    )
    return datetime.datetime.fromisoformat(timestamp) + time_left_duration


def _parse_league_ranks(spawn_pokemon_name, text):
    matches = list(_RANK_PATTERN.finditer(text))
    # A rank left unread would be a wanted Pokémon silently missed.
    if len(matches) != len(_RANK_TITLE_PATTERN.findall(text)):
        raise SpawnMessageFormatError(f"Unreadable league rank: {text!r}")

    league_ranks = []
    for match in matches:
        if match["league"] not in _LEAGUES:
            raise SpawnMessageFormatError(f"Unknown league: {match['league']!r}")
        league_ranks.append(
            LeagueRank(
                league=_LEAGUES[match["league"]],
                rank=int(match["rank"]),
                pokemon_name=match["name"] or spawn_pokemon_name,
                level=float(match["level"]),
                cp=int(match["cp"]),
            )
        )
    return tuple(league_ranks)
