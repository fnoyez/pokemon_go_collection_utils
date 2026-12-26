import dataclasses
import datetime

import streamlit as st

from pokemon_go_collection import secret_files as secret_files_m
from pokemon_go_collection.services import discord_watch as discord_watch_m
from pokemon_go_collection.services import shundos as shundos_m
from pokemon_go_collection.services import wanted_spawns as wanted_spawns_m
from pokemon_go_collection.sources import spawn_messages as spawn_messages_m

# The labels the tab shows, part of what the tab is.
_STATE_LABELS = {
    discord_watch_m.WatchState.OFF: ":gray[●] Off",
    discord_watch_m.WatchState.INCOMPLETE: ":orange[●] Settings missing",
    discord_watch_m.WatchState.CONNECTING: ":orange[●] Connecting",
    discord_watch_m.WatchState.WAITING_FOR_APPROVAL: (
        ":orange[●] Waiting for your approval, in the Discord app"
    ),
    discord_watch_m.WatchState.LISTENING: ":green[●] Listening",
    discord_watch_m.WatchState.DISCONNECTED: ":red[●] Disconnected, trying again",
    discord_watch_m.WatchState.NOT_AUTHORIZED: ":red[●] Not authorized",
}
# The session state key counting the changes to the wanted list. It is part of
# the key of each table editing the list, so that a change made in one is shown
# in all, and none applies its edits to rows that have moved.
_REVISION_KEY = "wanted_spawns_revision"


def render_discord_watch_page(cfg, status):
    st.header("Discord watch")
    st.caption(
        "While on, the watch reads the messages of the chosen Discord channels as "
        "they come, through the Discord app of this computer, and posts those "
        "announcing a wanted Pokémon to your own channel."
    )
    _render_switch(cfg.db_file_path, status)
    _render_status(cfg.db_file_path, status)
    wanted_tab, alerts_tab, settings_tab = st.tabs(
        ["Wanted Pokémon", "Recent alerts", "Settings"]
    )
    with wanted_tab:
        _render_wanted_spawns(cfg.db_file_path)
    with alerts_tab:
        _render_recent_alerts(cfg.db_file_path)
    with settings_tab:
        _render_settings(cfg, status)


def _render_switch(db_file_path, status):
    config = discord_watch_m.load_watch_config(db_file_path)
    st.session_state["discord_watch_is_enabled"] = config.is_enabled
    st.toggle(
        "Watch on",
        key="discord_watch_is_enabled",
        on_change=_save_is_enabled,
        args=(db_file_path, status),
    )


def _save_is_enabled(db_file_path, status):
    discord_watch_m.save_is_enabled(
        db_file_path, st.session_state["discord_watch_is_enabled"]
    )
    status.wake_event.set()


@st.fragment(run_every=datetime.timedelta(seconds=5))
def _render_status(db_file_path, status):
    parts = [_STATE_LABELS[status.state]]
    if status.note is not None:
        parts.append(status.note)
    if status.last_message_time is not None:
        parts.append(
            f"messages read: {status.read_messages_nb}, the last at "
            f"{status.last_message_time.astimezone():%H:%M:%S}"
        )
    st.markdown(" · ".join(parts))
    if status.state == discord_watch_m.WatchState.NOT_AUTHORIZED:
        if st.button("Try again"):
            status.wake_event.set()
    if status.heartbeat_error is not None:
        st.warning(f"The heartbeat is not posted: {status.heartbeat_error}")
    channel_names = discord_watch_m.load_watch_config(db_file_path).channel_names
    for channel_id, error in status.channel_errors.items():
        channel_name = channel_names.get(channel_id) or channel_id
        st.warning(f"Channel {channel_name} is not listened to: {error}")
    if status.unreadable_messages_nb > 0:
        with st.expander(f"Messages not understood: {status.unreadable_messages_nb}"):
            st.caption("The last one:")
            st.code(status.last_unreadable_message, language=None)


def _render_wanted_spawns(db_file_path):
    catalog = wanted_spawns_m.load_catalog(db_file_path)
    wanted_spawns = wanted_spawns_m.load_wanted_spawns(db_file_path)
    st.session_state.setdefault(_REVISION_KEY, 0)

    st.subheader("Choose")
    entry = st.selectbox(
        "Pokémon",
        catalog.entries,
        index=None,
        format_func=lambda entry: entry.name,
        placeholder="Type a name",
        filter_mode="contains",
        key="wanted_spawns_entry",
    )
    if entry is not None:
        _render_line_choice(db_file_path, catalog, wanted_spawns, entry)

    st.subheader(f"Current list ({len(wanted_spawns)})")
    if wanted_spawns:
        _render_wanted_list(db_file_path, catalog, wanted_spawns)
    else:
        st.caption("Nothing yet: choose a Pokémon above.")


def _render_line_choice(db_file_path, catalog, wanted_spawns, chosen_entry):
    st.caption(
        "The Pokémon of its evolutionary line. A wanted one is alerted on when it "
        "spawns itself, or as a Pokémon evolving into it; the minimum level and the "
        "gender are those of the spawn. A league is left out when its rank 1 is the "
        "hundo."
    )
    line_entry_ids = shundos_m.collect_evolution_lines(
        catalog.evolution_edges, [chosen_entry.entry_id]
    )
    pairs = wanted_spawns_m.find_line_iv_targets(catalog, line_entry_ids)
    hundo_column, pvp_column = st.columns([4, 5])
    for column, title, kind, kind_pairs in (
        (
            hundo_column,
            "Hundos",
            "hundo",
            [pair for pair in pairs if pair[1] == wanted_spawns_m.IvTarget.HUNDO],
        ),
        (
            pvp_column,
            "PvP rank 1",
            "pvp",
            [pair for pair in pairs if pair[1] != wanted_spawns_m.IvTarget.HUNDO],
        ),
    ):
        with column:
            st.markdown(f"**{title}**")
            if not kind_pairs:
                st.caption("In every league, the rank 1 is the hundo.")
                continue
            _render_editor(
                db_file_path,
                kind_pairs,
                wanted_spawns,
                f"{kind}_{chosen_entry.entry_id}",
                shows_iv_target=kind == "pvp",
            )


def _render_editor(
    db_file_path, pairs, wanted_spawns, name, is_list=False, shows_iv_target=True
):
    """Render a table editing the wanted spawns of `pairs` of an entry and an IV target.

    The current list deletes its rows; the choice of a line has a box to tick
    in each instead.
    """
    rows = []
    for entry, iv_target in pairs:
        wanted_spawn = wanted_spawns.get((entry.entry_id, iv_target))
        row = {"pokemon": entry.name}
        if shows_iv_target:
            row["iv_target"] = wanted_spawns_m.IV_TARGET_LABELS[iv_target]
        if not is_list:
            row["is_wanted"] = wanted_spawn is not None
        row["is_active"] = wanted_spawn is not None and wanted_spawn.is_active
        row["min_level"] = None if wanted_spawn is None else wanted_spawn.min_level
        row["gender"] = (
            None
            if wanted_spawn is None or wanted_spawn.gender is None
            else wanted_spawn.gender.value
        )
        rows.append(row)

    editor_key = f"wanted_spawns_{name}_{st.session_state[_REVISION_KEY]}"
    st.data_editor(
        rows,
        key=editor_key,
        height=compute_table_height(len(rows)),
        hide_index=True,
        num_rows="delete" if is_list else "fixed",
        disabled=["pokemon", "iv_target"],
        column_config={
            "pokemon": "Pokémon",
            "iv_target": "IVs",
            "is_wanted": st.column_config.CheckboxColumn("Wanted"),
            "is_active": st.column_config.CheckboxColumn(
                "Active", help="Untick to pause the alerts and keep the filters."
            ),
            "min_level": st.column_config.NumberColumn(
                "Min level", min_value=1, max_value=50, step=1, format="%d"
            ),
            "gender": st.column_config.SelectboxColumn(
                "Gender", options=[gender.value for gender in spawn_messages_m.Gender]
            ),
        },
        on_change=_save_edits,
        args=(
            db_file_path,
            [(entry.entry_id, iv_target) for entry, iv_target in pairs],
            editor_key,
        ),
    )


def compute_table_height(rows_nb, max_visible_rows_nb=30):
    """Return the height, in pixels, of a table showing its rows without scrolling.

    One of more than `max_visible_rows_nb` rows shows that many, and scrolls.
    """
    # Streamlit's own height of a row, the header being one more, and borders.
    return 35 * (min(rows_nb, max_visible_rows_nb) + 1) + 2


def _save_edits(db_file_path, keys, editor_key):
    edits = st.session_state[editor_key]
    wanted_spawns = wanted_spawns_m.load_wanted_spawns(db_file_path)
    for row_index, changes in edits["edited_rows"].items():
        entry_id, iv_target = keys[int(row_index)]
        wanted_spawn = apply_row_changes(
            wanted_spawns.get((entry_id, iv_target)), entry_id, iv_target, changes
        )
        if wanted_spawn is None:
            wanted_spawns_m.delete_wanted_spawn(db_file_path, entry_id, iv_target)
        else:
            wanted_spawns_m.save_wanted_spawn(db_file_path, wanted_spawn)
    for row_index in edits["deleted_rows"]:
        wanted_spawns_m.delete_wanted_spawn(db_file_path, *keys[int(row_index)])
    st.session_state[_REVISION_KEY] += 1


def apply_row_changes(wanted_spawn, entry_id, iv_target, changes):
    """Return the wanted spawn a table's row stands for once edited, or None if unwanted.

    `changes` maps the edited columns to their values. Setting a filter of a
    Pokémon not wanted yet makes it wanted.
    """
    if changes.get("is_wanted") is False:
        return None
    fields = {}
    if "is_active" in changes:
        fields["is_active"] = bool(changes["is_active"])
    if "min_level" in changes:
        min_level = changes["min_level"]
        fields["min_level"] = None if min_level is None else int(min_level)
    if "gender" in changes:
        gender = changes["gender"]
        fields["gender"] = None if gender is None else spawn_messages_m.Gender(gender)
    return dataclasses.replace(
        wanted_spawn or wanted_spawns_m.WantedSpawn(entry_id, iv_target), **fields
    )


def _render_wanted_list(db_file_path, catalog, wanted_spawns):
    st.caption("To remove rows, select them on their left, then delete them.")
    entries_by_id = {entry.entry_id: entry for entry in catalog.entries}
    _render_editor(
        db_file_path,
        [(entries_by_id[entry_id], iv_target) for entry_id, iv_target in wanted_spawns],
        wanted_spawns,
        "list",
        is_list=True,
    )


@st.fragment(run_every=datetime.timedelta(seconds=30))
def _render_recent_alerts(db_file_path):
    alerts = discord_watch_m.load_recent_alerts(db_file_path)
    if not alerts:
        st.caption("No alert yet.")
        return
    st.dataframe(
        [
            {
                **alert,
                "alert_time": _format_local_time(alert["alert_time"]),
                "despawn_time": _format_local_time(alert["despawn_time"]),
            }
            for alert in alerts
        ],
        hide_index=True,
        column_order=[
            "alert_time",
            "despawn_time",
            "name",
            "reason",
            "coordinates_url",
            "donor_coordinates_url",
            "iv",
            "cp",
            "level",
            "gender",
            "location",
        ],
        column_config={
            "alert_time": "Alerted",
            "despawn_time": "Leaves",
            "name": "Pokémon",
            "reason": "Wanted as",
            "coordinates_url": st.column_config.LinkColumn(
                "Coordinates", display_text="Open"
            ),
            "donor_coordinates_url": st.column_config.LinkColumn(
                "Donor coordinates", display_text="Open"
            ),
            "iv": "IVs",
            "cp": "CP",
            "level": "Level",
            "gender": "Gender",
            "location": "Location",
        },
    )


def _format_local_time(iso_time_text):
    """Return a stored time in the computer's time zone, or None for none."""
    if iso_time_text is None:
        return None
    return (
        f"{datetime.datetime.fromisoformat(iso_time_text).astimezone():%m-%d %H:%M:%S}"
    )


def _render_settings(cfg, status):
    db_file_path = cfg.db_file_path
    config = discord_watch_m.load_watch_config(db_file_path)
    st.subheader("Channels")
    st.caption(
        "In Discord, right-click a channel and choose *Copy Link*. The channels have "
        "to be of the Pokedex100 server, whose messages are the ones understood."
    )
    for channel_id, name in config.channel_names.items():
        name_column, button_column = st.columns([4, 1])
        name_column.markdown(f"#{name} ({channel_id})" if name else channel_id)
        if button_column.button("Remove", key=f"remove_channel_{channel_id}"):
            discord_watch_m.delete_channel(db_file_path, channel_id)
            status.wake_event.set()
            st.rerun()
    with st.form("discord_channel_form", clear_on_submit=True):
        channel_reference = st.text_input("Channel link or ID")
        if st.form_submit_button("Add") and channel_reference.strip():
            try:
                channel_id = discord_watch_m.parse_channel_reference(channel_reference)
            except ValueError as error:
                st.error(str(error))
            else:
                discord_watch_m.add_channel(db_file_path, channel_id)
                status.wake_event.set()
                st.rerun()

    st.subheader("Discord application")
    st.caption(
        "The *Application ID* of your application in the Discord developer portal, "
        "which needs `http://localhost` among its OAuth2 redirects."
    )
    with st.form("discord_application_form"):
        client_id = st.text_input("Application ID", value=config.client_id or "")
        if st.form_submit_button("Save"):
            discord_watch_m.save_client_id(db_file_path, client_id.strip() or None)
            status.wake_event.set()
            st.success("Saved.")

    st.subheader("Alerts")
    st.caption(
        "The alerts are posted by the webhook set in the Shundos watch tab, under "
        "*Discord*."
    )

    st.subheader("Heartbeat")
    st.caption(
        "A message telling that the watch runs, and what it reads in each channel. "
        "It is edited every minute, so give it a Discord channel of its own, with "
        "its own webhook."
    )
    is_set = (
        secret_files_m.read_secret(cfg.discord_heartbeat_webhook_url_file_path)
        is not None
    )
    st.caption("Webhook set." if is_set else "No webhook set: no heartbeat is posted.")
    with st.form("discord_heartbeat_form", clear_on_submit=True):
        webhook_url = st.text_input("Heartbeat webhook URL", type="password")
        if st.form_submit_button("Save") and webhook_url.strip():
            discord_watch_m.save_heartbeat_webhook_url(cfg, webhook_url.strip())
            status.wake_event.set()
            st.rerun()
    if is_set and st.button("Stop the heartbeat"):
        discord_watch_m.save_heartbeat_webhook_url(cfg, None)
        st.rerun()
