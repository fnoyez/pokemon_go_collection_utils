"""The list of wanted spawns, and which of them a spawn is, as docs/discord_watch.md describes."""

import collections
import dataclasses
import enum
import re
import unicodedata

from pokemon_go_collection import db as db_m
from pokemon_go_collection import pvp_ranks as pvp_ranks_m
from pokemon_go_collection.sources import spawn_messages as spawn_messages_m


class IvTarget(enum.Enum):
    """The IVs wanted: a hundo's, or those of rank 1 in a league."""

    HUNDO = "hundo"
    LITTLE_CUP = "little_cup"
    GREAT_LEAGUE = "great_league"
    ULTRA_LEAGUE = "ultra_league"


IV_TARGET_LABELS = {
    IvTarget.HUNDO: "Hundo",
    IvTarget.LITTLE_CUP: "Little Cup rank 1",
    IvTarget.GREAT_LEAGUE: "Great League rank 1",
    IvTarget.ULTRA_LEAGUE: "Ultra League rank 1",
}
PVP_IV_TARGETS = {
    pvp_ranks_m.League.LITTLE_CUP: IvTarget.LITTLE_CUP,
    pvp_ranks_m.League.GREAT_LEAGUE: IvTarget.GREAT_LEAGUE,
    pvp_ranks_m.League.ULTRA_LEAGUE: IvTarget.ULTRA_LEAGUE,
}


@dataclasses.dataclass(frozen=True)
class CatalogEntry:
    entry_id: str
    dex_number: int
    name: str


@dataclasses.dataclass(frozen=True)
class Catalog:
    """The Pokémon entries, in National Pokédex order, and their evolutions."""

    entries: tuple[CatalogEntry, ...]
    # An entry identifier to those of the entries it evolves into.
    evolution_edges: dict[str, list[str]]


@dataclasses.dataclass(frozen=True)
class WantedSpawn:
    entry_id: str
    iv_target: IvTarget
    is_active: bool = True
    # The filters on the spawn itself, None when they let everything through.
    min_level: int | None = None
    gender: spawn_messages_m.Gender | None = None


@dataclasses.dataclass(frozen=True)
class WantedMatch:
    """A wanted entry a spawn is, or evolves into."""

    entry: CatalogEntry
    iv_target: IvTarget
    # The rank the message gives; None for a hundo.
    league_rank: spawn_messages_m.LeagueRank | None


def load_catalog(db_file_path):
    with db_m.db_conn(db_file_path) as conn:
        entry_rows = conn.execute(
            """
            SELECT entry_id, dex_number, name
            FROM pokemon_entry
            ORDER BY dex_number, display_order
            """
        ).fetchall()
        evolution_rows = conn.execute(
            """
            SELECT source_entry_id, target_entry_id
            FROM pokemon_evolution
            """
        ).fetchall()
    evolution_edges = collections.defaultdict(list)
    for source_entry_id, target_entry_id in evolution_rows:
        evolution_edges[source_entry_id].append(target_entry_id)
    return Catalog(
        tuple(CatalogEntry(*entry_row) for entry_row in entry_rows),
        dict(evolution_edges),
    )


def load_wanted_spawns(db_file_path):
    """Return the wanted spawns, by (entry identifier, IV target), in catalog order."""
    with db_m.db_conn(db_file_path) as conn:
        rows = conn.execute(
            """
            SELECT w.entry_id, w.iv_target, w.is_active, w.min_level, w.gender
            FROM wanted_spawn AS w
            JOIN pokemon_entry AS e USING (entry_id)
            ORDER BY e.dex_number, e.display_order
            """
        ).fetchall()
    return {
        (entry_id, IvTarget(iv_target)): WantedSpawn(
            entry_id,
            IvTarget(iv_target),
            is_active=bool(is_active),
            min_level=min_level,
            gender=None if gender is None else spawn_messages_m.Gender(gender),
        )
        for entry_id, iv_target, is_active, min_level, gender in rows
    }


def save_wanted_spawn(db_file_path, wanted_spawn):
    """Add a wanted spawn, or replace the one of the same entry and IV target."""
    with db_m.db_conn(db_file_path) as conn:
        conn.execute(
            """
            INSERT INTO wanted_spawn (entry_id, iv_target, is_active, min_level, gender)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (entry_id, iv_target) DO UPDATE SET
              is_active = excluded.is_active,
              min_level = excluded.min_level,
              gender = excluded.gender
            """,
            (
                wanted_spawn.entry_id,
                wanted_spawn.iv_target.value,
                int(wanted_spawn.is_active),
                wanted_spawn.min_level,
                None if wanted_spawn.gender is None else wanted_spawn.gender.value,
            ),
        )


def delete_wanted_spawn(db_file_path, entry_id, iv_target):
    with db_m.db_conn(db_file_path) as conn:
        conn.execute(
            """
            DELETE FROM wanted_spawn
            WHERE entry_id = ? AND iv_target = ?
            """,
            (entry_id, iv_target.value),
        )


def find_line_iv_targets(catalog, line_entry_ids):
    """Return the (entry, IV target) pairs that can be wanted in an evolutionary line.

    The Little Cup is for the entries that evolve and are not an evolution
    themselves.
    """
    evolved_entry_ids = {
        target_entry_id
        for target_entry_ids in catalog.evolution_edges.values()
        for target_entry_id in target_entry_ids
    }
    return [
        (entry, iv_target)
        for entry in catalog.entries
        if entry.entry_id in line_entry_ids
        for iv_target in IvTarget
        if iv_target != IvTarget.LITTLE_CUP
        or (
            entry.entry_id in catalog.evolution_edges
            and entry.entry_id not in evolved_entry_ids
        )
    ]


def match_spawn(spawn, catalog, wanted_spawns):
    """Return the active wanted spawns that `spawn` is, in the order of `wanted_spawns`."""
    entries_by_id = {entry.entry_id: entry for entry in catalog.entries}
    species_entries = [
        entry for entry in catalog.entries if entry.dex_number == spawn.dex_number
    ]
    # The number tells the species, whatever the message names it.
    spawned_entries = (
        find_named_entries(spawn.pokemon_name, species_entries) or species_entries
    )
    reachable_entry_ids = _find_reachable_entry_ids(
        catalog.evolution_edges, [entry.entry_id for entry in spawned_entries]
    )

    league_ranks = {}
    if spawn.raw_iv == "15/15/15":
        for entry_id in reachable_entry_ids:
            league_ranks[(entry_id, IvTarget.HUNDO)] = None
    for league_rank in spawn.league_ranks:
        if league_rank.rank != 1:
            continue
        for entry in find_ranked_entries(league_rank, catalog, reachable_entry_ids):
            iv_target = PVP_IV_TARGETS[league_rank.league]
            league_ranks[(entry.entry_id, iv_target)] = league_rank

    return [
        WantedMatch(entries_by_id[entry_id], iv_target, league_ranks[key])
        for key, wanted_spawn in wanted_spawns.items()
        for entry_id, iv_target in [key]
        if key in league_ranks
        and wanted_spawn.is_active
        and (wanted_spawn.min_level is None or spawn.level >= wanted_spawn.min_level)
        and (wanted_spawn.gender is None or spawn.gender == wanted_spawn.gender)
    ]


def find_named_entries(name, entries):
    """Return the entries a name used by a message may stand for.

    There are several when the name does not tell the form, and none when no
    entry is of the species.
    """
    species_entries = _select_species_entries(name, entries)
    return _select_told_form_entries(name, species_entries) or _select_base_entries(
        species_entries
    )


def _select_species_entries(name, entries):
    """Return the entries of the species `name` holds the name of."""
    name_words = _split_words(name)
    species_entries = []
    longest_species_words = set()
    for entry in entries:
        species_words, _ = _split_entry_words(entry)
        if not species_words <= name_words:
            continue
        # `Porygon-Z` holds the name of Porygon too.
        if len(species_words) > len(longest_species_words):
            longest_species_words = species_words
            species_entries = []
        if species_words == longest_species_words:
            species_entries.append(entry)
    return species_entries


def _split_words(text):
    """Return the words of a name, without case, accents, and apostrophes."""
    decomposed_text = unicodedata.normalize("NFKD", text.casefold())
    plain_text = "".join(
        character
        for character in decomposed_text
        if not unicodedata.combining(character) and character not in "'’"
    )
    return set(re.findall(r"\w+|[♂♀!?]", plain_text))


def _split_entry_words(entry):
    """Return the words of an entry's species and form: `Darumaka (Galarian)`."""
    species_name, _, form_label = entry.name.partition(" (")
    return _split_words(species_name), _split_words(form_label)


def _select_told_form_entries(name, species_entries):
    """Return the entries, among those of a species, of the form `name` tells, if any."""
    name_words = _split_words(name)
    shared_words_nbs = []
    for entry in species_entries:
        species_words, label_words = _split_entry_words(entry)
        shared_words_nbs.append(len((name_words - species_words) & label_words))
    most_shared_words_nb = max(shared_words_nbs, default=0)
    return [
        entry
        for entry, shared_words_nb in zip(
            species_entries, shared_words_nbs, strict=True
        )
        if shared_words_nb == most_shared_words_nb > 0
    ]


def _select_base_entries(species_entries):
    """Return the entry of a species named after it alone, or all when there is none."""
    return [
        entry for entry in species_entries if not _split_entry_words(entry)[1]
    ] or species_entries


def _find_reachable_entry_ids(evolution_edges, entry_ids):
    """Return `entry_ids` with every entry they evolve into, directly or not."""
    reachable_entry_ids = set()
    pending_entry_ids = list(entry_ids)
    while pending_entry_ids:
        entry_id = pending_entry_ids.pop()
        if entry_id not in reachable_entry_ids:
            reachable_entry_ids.add(entry_id)
            pending_entry_ids.extend(evolution_edges.get(entry_id, []))
    return reachable_entry_ids


def find_ranked_entries(league_rank, catalog, reachable_entry_ids):
    """Return the entries a ranked Pokémon may be.

    A form the name does not tell is told by what the spawn can become. The
    catalog misses some evolutions, such as Dewott's into Hisuian Samurott, so
    a Pokémon the spawn does not lead to is still the one its name tells.
    """
    name = league_rank.pokemon_name
    species_entries = _select_species_entries(name, catalog.entries)
    told_entries = _select_told_form_entries(name, species_entries)
    candidate_entries = told_entries or species_entries
    candidate_entries = [
        entry for entry in candidate_entries if entry.entry_id in reachable_entry_ids
    ] or candidate_entries
    return (
        candidate_entries if told_entries else _select_base_entries(candidate_entries)
    )
