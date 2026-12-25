"""Add the notifications configured on the Pokedex100 Discord server to the wanted list.

The file, such as data/pokedex100_notifications.txt, holds one notification per
line, as the server's bot lists them:

    --- No.479 Rotom IV100
    --- No.713 Hisuian Avalugg great league
    --- No.845 Cramorant great league LV27

`IV100` is a hundo; a league is its rank 1, for the Pokémon and for those it
evolves into; `LV` is the minimum level of the spawn. A Pokémon named without
its form stands for all its forms.

    uv run python scripts/import_pokedex100_notifications.py FILE --dry-run
    uv run python scripts/import_pokedex100_notifications.py FILE

An item already on the list is left as it is.
"""

import argparse
import dataclasses
import logging
import pathlib
import re

from pokemon_go_collection import config as config_m
from pokemon_go_collection import logging_setup as logging_setup_m
from pokemon_go_collection.services import wanted_spawns as wanted_spawns_m

logger = logging.getLogger(__name__)

_NOTIFICATION_PATTERN = re.compile(
    r"""
    ^---\ No\.(?P<dex_number>\d+)
    \ (?P<name>.+?)
    (?:\ all\ forms?)?
    (?:\ (?P<league>great|ultra)\ league)?
    (?:\ LV(?P<min_level>\d+))?
    (?P<hundo>\ IV100)?$
    """,
    re.VERBOSE,
)
_LEAGUE_IV_TARGETS = {
    "great": wanted_spawns_m.IvTarget.GREAT_LEAGUE,
    "ultra": wanted_spawns_m.IvTarget.ULTRA_LEAGUE,
}


@dataclasses.dataclass(frozen=True)
class Notification:
    dex_number: int
    name: str
    iv_target: wanted_spawns_m.IvTarget
    min_level: int | None


def main():
    parser = argparse.ArgumentParser(
        description="Add the Pokedex100 notifications to the wanted list",
        allow_abbrev=False,
    )
    parser.add_argument("notifications_file_path", type=pathlib.Path)
    parser.add_argument(
        "--dry-run", action="store_true", help="show the items without adding them"
    )
    args = parser.parse_args()

    logging_setup_m.setup_logging(logging_level=logging.INFO)
    cfg = config_m.load_config(
        config_m.DEFAULT_APP_HOME_FOLDER_PATH,
        config_m.DEFAULT_BACKUP_FOLDER_PATH,
        config_m.REPOSITORY_FOLDER_PATH,
    )
    notifications = parse_notifications(
        args.notifications_file_path.read_text(encoding="utf-8")
    )
    catalog = wanted_spawns_m.load_catalog(cfg.db_file_path)
    known_wanted_spawns = wanted_spawns_m.load_wanted_spawns(cfg.db_file_path)
    entries_by_id = {entry.entry_id: entry for entry in catalog.entries}

    added_nb = 0
    for notification in notifications:
        wanted_spawns, left_out_entries = build_wanted_spawns(notification, catalog)
        texts = []
        for wanted_spawn in wanted_spawns:
            text = entries_by_id[wanted_spawn.entry_id].name
            key = (wanted_spawn.entry_id, wanted_spawn.iv_target)
            if key in known_wanted_spawns:
                text += " (already on the list)"
            else:
                known_wanted_spawns[key] = wanted_spawn
                added_nb += 1
                if not args.dry_run:
                    wanted_spawns_m.save_wanted_spawn(cfg.db_file_path, wanted_spawn)
            texts.append(text)
        texts.extend(
            f"{entry.name} (left out, its rank 1 is the hundo)"
            for entry in left_out_entries
        )
        print(f"{_build_notification_text(notification)}: {', '.join(texts)}")
    logger.info(
        f"Notifications: {len(notifications)}, "
        f"items {'to add' if args.dry_run else 'added'}: {added_nb}"
    )


def parse_notifications(text):
    """Return the notifications of a list; a line starting as one has to be readable."""
    notifications = []
    for line in text.splitlines():
        if not line.startswith("---"):
            continue
        match = _NOTIFICATION_PATTERN.match(line.strip())
        # A notification is for a hundo or for a league.
        if match is None or (match["league"] is None) == (match["hundo"] is None):
            raise ValueError(f"Unreadable notification: {line!r}")
        notifications.append(
            Notification(
                int(match["dex_number"]),
                match["name"],
                (
                    wanted_spawns_m.IvTarget.HUNDO
                    if match["league"] is None
                    else _LEAGUE_IV_TARGETS[match["league"]]
                ),
                None if match["min_level"] is None else int(match["min_level"]),
            )
        )
    return notifications


def build_wanted_spawns(notification, catalog):
    """Return the wanted spawns of a notification, and the entries its league is not offered for."""
    entry_ids = {
        entry.entry_id for entry in find_notified_entries(notification, catalog)
    }
    if notification.iv_target != wanted_spawns_m.IvTarget.HUNDO:
        entry_ids = wanted_spawns_m.find_reachable_entry_ids(
            catalog.evolution_edges, entry_ids
        )
    offered_entry_ids = {
        entry.entry_id
        for entry, iv_target in wanted_spawns_m.find_line_iv_targets(catalog, entry_ids)
        if iv_target == notification.iv_target
    }
    entries = [entry for entry in catalog.entries if entry.entry_id in entry_ids]
    wanted_spawns = [
        wanted_spawns_m.WantedSpawn(
            entry.entry_id, notification.iv_target, min_level=notification.min_level
        )
        for entry in entries
        if entry.entry_id in offered_entry_ids
    ]
    left_out_entries = [
        entry for entry in entries if entry.entry_id not in offered_entry_ids
    ]
    return wanted_spawns, left_out_entries


def find_notified_entries(notification, catalog):
    """Return the entries a notification names: a form's, or all those of the species."""
    species_entries = [
        entry
        for entry in catalog.entries
        if entry.dex_number == notification.dex_number
    ]
    species_name = species_entries[0].name.partition(" (")[0]
    name_words = _split_name(notification.name)
    species_words = _split_name(species_name)
    if name_words == species_words:
        return species_entries
    entries = wanted_spawns_m.find_named_entries(notification.name, species_entries)
    # The base form is what an unknown form is taken for.
    if not species_words < name_words or any(
        "(" not in entry.name for entry in entries
    ):
        raise ValueError(f"Unknown Pokémon: {notification}")
    return entries


def _split_name(name):
    return set(re.findall(r"\w+", name.casefold()))


def _build_notification_text(notification):
    parts = [
        f"{notification.dex_number} {notification.name}",
        wanted_spawns_m.IV_TARGET_LABELS[notification.iv_target],
    ]
    if notification.min_level is not None:
        parts.append(f"L{notification.min_level}+")
    return ", ".join(parts)


if __name__ == "__main__":
    main()
