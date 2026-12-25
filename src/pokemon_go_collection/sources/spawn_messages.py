"""The spawn a message of a coordinates channel announces, whichever server it is from."""

import dataclasses
import datetime
import enum

from pokemon_go_collection import pvp_ranks as pvp_ranks_m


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
    post_time: datetime.datetime
    # None when the message does not tell the time left.
    despawn_time: datetime.datetime | None
    # The link open to every member, and the one for the server's donors. A
    # channel may give the latter alone.
    coordinates_url: str | None
    donor_coordinates_url: str | None
    # Empty outside the PvP channels.
    league_ranks: tuple[LeagueRank, ...]
