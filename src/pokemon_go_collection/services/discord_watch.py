"""The Discord watch, as docs/discord_watch.md describes it."""

import collections
import dataclasses
import datetime
import enum
import http.client
import logging
import re
import threading
import time

from pokemon_go_collection import db as db_m
from pokemon_go_collection import secret_files as secret_files_m
from pokemon_go_collection.services import wanted_spawns as wanted_spawns_m
from pokemon_go_collection.sources import discord as discord_m
from pokemon_go_collection.sources import discord_rpc as discord_rpc_m
from pokemon_go_collection.sources import pokedex100 as pokedex100_m
from pokemon_go_collection.sources import spawn_messages as spawn_messages_m

logger = logging.getLogger(__name__)

# A channel's identifier, alone or at the end of the link Discord copies.
_CHANNEL_REFERENCE_PATTERN = re.compile(
    r"(?:https://discord\.com/channels/\d+/)?(?P<channel_id>\d{15,20})/?"
)


# What an alert says of a rank 1 that is not one for every specimen, part of what
# the alert is.
_RANK_SCOPE_LABELS = {
    wanted_spawns_m.RankScope.WITHOUT_BEST_BUDDY: "without best buddy",
    wanted_spawns_m.RankScope.BEST_BUDDY: "as best buddy",
    wanted_spawns_m.RankScope.ANNOUNCED: "as announced",
}


class WatchState(enum.Enum):
    OFF = "off"
    INCOMPLETE = "incomplete"
    CONNECTING = "connecting"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    LISTENING = "listening"
    # The connection is tried again shortly.
    DISCONNECTED = "disconnected"
    # The connection is tried again when the user asks.
    NOT_AUTHORIZED = "not_authorized"


# How the heartbeat shows each state, part of what the heartbeat is.
_HEARTBEAT_STATE_LABELS = {
    WatchState.OFF: "⚪ **Off**",
    WatchState.INCOMPLETE: "🟠 **Settings missing**",
    WatchState.CONNECTING: "🟠 **Connecting**",
    WatchState.WAITING_FOR_APPROVAL: (
        "🟠 **Waiting for your approval, in the Discord app**"
    ),
    WatchState.LISTENING: "🟢 **Listening**",
    WatchState.DISCONNECTED: "🔴 **Disconnected, trying again**",
    WatchState.NOT_AUTHORIZED: "🔴 **Not authorized**",
}


class ComputerSleepError(Exception):
    """The computer slept during a session, which may have missed messages."""


@dataclasses.dataclass(frozen=True)
class DiscordWatchConfig:
    is_enabled: bool
    # The identifier of the user's application in the Discord developer portal.
    client_id: str | None
    # A channel identifier to its name, None until the watch has connected.
    channel_names: dict[str, str | None]


class ChannelActivity:
    """The recent messages of a channel, by the time they were posted."""

    def __init__(self):
        self.last_post_time = None
        # A message identifier to its post time and whether it was understood.
        # By identifier, since a message is read again at each connection.
        self._messages = {}

    def record_message(
        self,
        message_id,
        post_time,
        is_understood,
        retention_duration=datetime.timedelta(hours=1),
    ):
        """Record a message, and forget those posted `retention_duration` before the last."""
        self._messages[message_id] = (post_time, is_understood)
        if self.last_post_time is None or post_time > self.last_post_time:
            self.last_post_time = post_time
        self._messages = {
            message_id: message
            for message_id, message in self._messages.items()
            if self.last_post_time - message[0] <= retention_duration
        }

    def count_messages(self, start_time):
        """Return how many messages were posted since `start_time`, and how many of them were not understood."""
        understood_flags = [
            is_understood
            for post_time, is_understood in self._messages.values()
            if post_time >= start_time
        ]
        return len(understood_flags), understood_flags.count(False)


class DiscordWatchStatus:
    """What the watch is doing, written by its thread and read by the tab."""

    def __init__(self):
        self.state = WatchState.OFF
        self.note = None
        # A channel identifier to why it cannot be listened to.
        self.channel_errors = {}
        self.read_messages_nb = 0
        self.last_message_time = None
        self.unreadable_messages_nb = 0
        self.last_unreadable_message = None
        self.consecutive_unreadable_messages_nb = 0
        # A channel identifier to its ChannelActivity.
        self.channel_activities = collections.defaultdict(ChannelActivity)
        self.last_heartbeat_time = None
        # The webhook and the state of the last heartbeat: a change of either
        # is not left to wait for the next one.
        self.last_heartbeat_key = None
        # Why the last heartbeat was not posted, None when it was.
        self.heartbeat_error = None
        # Set to have the watch look at its settings now.
        self.wake_event = threading.Event()

    def set_state(self, state, note=None):
        if (state, note) != (self.state, self.note):
            parts = [f"Discord watch: {state.value}"]
            if note is not None:
                parts.append(note)
            logger.info(", ".join(parts))
        self.state = state
        self.note = note


def run_discord_watch_loop(
    cfg,
    status,
    stop_event,
    poll_duration=datetime.timedelta(seconds=5),
    retry_duration=datetime.timedelta(seconds=30),
):
    """Listen while the watch is on, until `stop_event` is set.

    An error ends the connection rather than the watch, which connects again
    after `retry_duration`. A refused authorization waits for the user to change
    the settings or ask to try again, since each attempt opens a prompt in
    Discord.
    """
    while not stop_event.is_set():
        wait_duration = poll_duration
        config = load_watch_config(cfg.db_file_path)
        webhook_url = secret_files_m.read_secret(cfg.discord_webhook_url_file_path)
        missing_settings = find_missing_settings(config, webhook_url)
        if not config.is_enabled:
            status.set_state(WatchState.OFF)
        elif missing_settings:
            status.set_state(
                WatchState.INCOMPLETE, f"Missing: {', '.join(missing_settings)}"
            )
        else:
            try:
                run_session(cfg, config, webhook_url, status, stop_event, poll_duration)
                continue
            except discord_rpc_m.RpcAuthorizationError as error:
                status.set_state(WatchState.NOT_AUTHORIZED, str(error))
                wait_duration = None
            except (discord_rpc_m.RpcError, OSError, ComputerSleepError) as error:
                status.set_state(WatchState.DISCONNECTED, str(error))
                wait_duration = retry_duration
            except Exception as error:
                logger.exception("Discord watch failed")
                status.set_state(
                    WatchState.DISCONNECTED, f"{type(error).__name__}: {error}"
                )
                wait_duration = retry_duration
        update_heartbeat(cfg, config, status)
        status.wake_event.wait(
            None if wait_duration is None else wait_duration.total_seconds()
        )
        status.wake_event.clear()


def load_watch_config(db_file_path):
    with db_m.db_conn(db_file_path) as conn:
        is_enabled, client_id = conn.execute(
            """
            SELECT is_enabled, client_id
            FROM discord_watch_config
            """
        ).fetchone()
        channel_rows = conn.execute(
            """
            SELECT channel_id, name
            FROM watched_channel
            ORDER BY rowid
            """
        ).fetchall()
    return DiscordWatchConfig(bool(is_enabled), client_id, dict(channel_rows))


def find_missing_settings(config, webhook_url):
    """Return what the watch still needs to run, in words."""
    missing_settings = []
    if config.client_id is None:
        missing_settings.append("the application ID")
    if not config.channel_names:
        missing_settings.append("a channel")
    if webhook_url is None:
        missing_settings.append("the Discord webhook")
    return missing_settings


def run_session(
    cfg,
    config,
    webhook_url,
    status,
    stop_event,
    poll_duration,
    min_sleep_duration=datetime.timedelta(seconds=10),
):
    """Connect to the Discord client and handle its messages, until the settings change.

    Raises ComputerSleepError once the computer has slept `min_sleep_duration`.
    """
    status.set_state(WatchState.CONNECTING)
    initial_sleep_duration = _read_sleep_duration()
    with discord_rpc_m.RpcConnection(
        discord_rpc_m.find_socket_path(), config.client_id
    ) as connection:
        discord_rpc_m.log_in(
            connection,
            config.client_id,
            cfg.discord_rpc_access_token_file_path,
            lambda: _announce_approval(cfg, config, webhook_url, status),
        )
        for message in open_channels(cfg.db_file_path, connection, config, status):
            handle_message(cfg.db_file_path, webhook_url, status, message)
        status.set_state(WatchState.LISTENING)

        while not stop_event.is_set():
            event = connection.receive_event(
                timeout_duration=poll_duration.total_seconds()
            )
            if event is not None and event["evt"] == "MESSAGE_CREATE":
                handle_message(
                    cfg.db_file_path, webhook_url, status, event["data"]["message"]
                )
            current_config = load_watch_config(cfg.db_file_path)
            if _has_other_settings(current_config, config):
                return
            # Why a sleep calls for a new connection: docs/discord_watch.md,
            # *Connection*.
            if (
                _read_sleep_duration() - initial_sleep_duration
                >= min_sleep_duration.total_seconds()
            ):
                raise ComputerSleepError("The computer slept")
            update_heartbeat(cfg, current_config, status)


def _read_sleep_duration():
    """Return how long the computer has slept since it started, in seconds."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(
        time.CLOCK_MONOTONIC
    )


def _announce_approval(cfg, config, webhook_url, status):
    status.set_state(WatchState.WAITING_FOR_APPROVAL)
    discord_m.post_webhook_message(
        webhook_url,
        (
            "The Discord watch needs your approval: accept the prompt in the Discord "
            "desktop app. If it has gone, use *Try again* in the Discord watch tab."
        ),
    )
    update_heartbeat(cfg, config, status)


def update_heartbeat(
    cfg, config, status, interval_duration=datetime.timedelta(minutes=1)
):
    """Edit the heartbeat message, when it is due and has a webhook.

    It is called by the thread of the watch, between two messages, so that a
    recent heartbeat proves that the watch itself runs. A failure is noted in
    the status and tried again after `interval_duration`: it never stops the watch.
    """
    webhook_url = secret_files_m.read_secret(
        cfg.discord_heartbeat_webhook_url_file_path
    )
    if webhook_url is None:
        status.heartbeat_error = None
        status.last_heartbeat_key = None
        return
    now = datetime.datetime.now(datetime.timezone.utc)
    heartbeat_key = (webhook_url, status.state)
    if (
        heartbeat_key == status.last_heartbeat_key
        and now - status.last_heartbeat_time < interval_duration
    ):
        return
    status.last_heartbeat_key = heartbeat_key
    status.last_heartbeat_time = now
    message_id = _load_heartbeat_message_id(cfg.db_file_path)
    try:
        new_message_id = discord_m.update_webhook_message(
            webhook_url, message_id, build_heartbeat_message(config, status, now)
        )
    # A ValueError is a webhook URL that is not one, or an answer that is not JSON.
    except (OSError, http.client.HTTPException, ValueError) as error:
        # Logged once, rather than at each heartbeat while the network is out.
        if status.heartbeat_error is None:
            logger.warning(f"Heartbeat not posted: {error}")
        status.heartbeat_error = str(error)
        return
    status.heartbeat_error = None
    if new_message_id != message_id:
        _save_heartbeat_message_id(cfg.db_file_path, new_message_id)


def _load_heartbeat_message_id(db_file_path):
    with db_m.db_conn(db_file_path) as conn:
        (message_id,) = conn.execute(
            """
            SELECT heartbeat_message_id
            FROM discord_watch_config
            """
        ).fetchone()
    return message_id


def build_heartbeat_message(
    config, status, now, window_duration=datetime.timedelta(minutes=10)
):
    """Return the text of the heartbeat: the state and, when listening, each channel's activity."""
    parts = [
        _HEARTBEAT_STATE_LABELS[status.state],
        f"updated {_build_relative_time(now)}",
    ]
    if status.note is not None:
        parts.append(status.note)
    lines = [" · ".join(parts)]
    if status.state == WatchState.LISTENING:
        window_minutes_nb = int(window_duration.total_seconds() // 60)
        lines.append(f"Messages posted in the last {window_minutes_nb} min:")
        for channel_id, name in config.channel_names.items():
            activity_text = _build_channel_activity_text(
                status, channel_id, now - window_duration
            )
            lines.append(f"- #{name or channel_id}: {activity_text}")
    return "\n".join(lines)


def _build_relative_time(time_value):
    """Return a time as Discord shows it by how long ago it was, kept up to date."""
    return f"<t:{int(time_value.timestamp())}:R>"


def _build_channel_activity_text(status, channel_id, start_time):
    if channel_id in status.channel_errors:
        return f"⚠️ not listened to: {status.channel_errors[channel_id]}"
    activity = status.channel_activities[channel_id]
    messages_nb, not_understood_nb = activity.count_messages(start_time)
    parts = [f"{messages_nb} read", f"{not_understood_nb} not understood"]
    if activity.last_post_time is None:
        parts.append("no message seen yet")
    else:
        parts.append(f"last one {_build_relative_time(activity.last_post_time)}")
    return ", ".join(parts)


def _save_heartbeat_message_id(db_file_path, message_id):
    with db_m.db_conn(db_file_path) as conn:
        conn.execute(
            """
            UPDATE discord_watch_config
            SET heartbeat_message_id = ?
            """,
            (message_id,),
        )


def open_channels(db_file_path, connection, config, status):
    """Subscribe to the channels, and return the recent messages Discord gives for them.

    Those are what was missed while not connected. A channel that cannot be
    listened to is noted in the status, and leaves the others watched.
    """
    status.channel_errors = {}
    recent_messages = []
    for channel_id in config.channel_names:
        try:
            # Subscribed first, so that no message falls in between.
            connection.request(
                "SUBSCRIBE", {"channel_id": channel_id}, event="MESSAGE_CREATE"
            )
            channel = connection.request("GET_CHANNEL", {"channel_id": channel_id})
        except discord_rpc_m.RpcError as error:
            # Without a code, it is the connection that failed.
            if error.code is None:
                raise
            logger.warning(f"Channel {channel_id} not listened to: {error}")
            status.channel_errors = {**status.channel_errors, channel_id: str(error)}
            continue
        _save_channel_name(db_file_path, channel_id, channel["name"])
        recent_messages.extend(channel["messages"])
    return recent_messages


def _save_channel_name(db_file_path, channel_id, name):
    with db_m.db_conn(db_file_path) as conn:
        conn.execute(
            """
            UPDATE watched_channel
            SET name = ?
            WHERE channel_id = ?
            """,
            (name, channel_id),
        )


def handle_message(
    db_file_path, webhook_url, status, message, unreadable_messages_nb_to_report=10
):
    """Alert on a message announcing a wanted spawn, unless it was already alerted.

    An alert that cannot be sent raises, and is not recorded: the message is
    among the recent ones read at the next connection.
    """
    now = datetime.datetime.now(datetime.timezone.utc)
    status.read_messages_nb += 1
    status.last_message_time = now
    activity = status.channel_activities[message["channel_id"]]
    post_time = datetime.datetime.fromisoformat(message["timestamp"])
    try:
        spawn = pokedex100_m.parse_spawn_message(message)
    except spawn_messages_m.SpawnMessageFormatError as error:
        activity.record_message(message["id"], post_time, is_understood=False)
        logger.warning(f"Message not read: {error}")
        status.unreadable_messages_nb += 1
        status.last_unreadable_message = message["content"]
        status.consecutive_unreadable_messages_nb += 1
        # One alone may be an announcement; many in a row are a new format,
        # which would leave the watch silent.
        if (
            status.consecutive_unreadable_messages_nb
            == unreadable_messages_nb_to_report
        ):
            discord_m.post_webhook_message(
                webhook_url,
                (
                    f"The Discord watch could not read the last "
                    f"{unreadable_messages_nb_to_report} messages: their format may "
                    "have changed."
                ),
            )
        return
    activity.record_message(message["id"], post_time, is_understood=True)
    status.consecutive_unreadable_messages_nb = 0

    if is_expired(spawn, now) or is_alerted(db_file_path, spawn.message_id):
        return
    matches = wanted_spawns_m.match_spawn(
        spawn,
        wanted_spawns_m.load_catalog(db_file_path),
        wanted_spawns_m.load_wanted_spawns(db_file_path),
    )
    if not matches:
        return
    discord_m.post_webhook_message(
        webhook_url, build_alert_message(spawn, matches, now)
    )
    record_alert(db_file_path, spawn, matches, now)
    delete_old_alerts(db_file_path, now)
    logger.info(f"Alerted: {spawn.pokemon_name}, {build_reason(spawn, matches)}")


def is_expired(
    spawn,
    now,
    min_remaining_duration=datetime.timedelta(minutes=1),
    unknown_despawn_duration=datetime.timedelta(minutes=30),
):
    """Tell whether a spawn is gone, or about to be.

    One whose message does not tell the time left is taken to last
    `unknown_despawn_duration` from the message.
    """
    despawn_time = spawn.despawn_time or spawn.post_time + unknown_despawn_duration
    return despawn_time - now < min_remaining_duration


def is_alerted(db_file_path, message_id):
    with db_m.db_conn(db_file_path) as conn:
        row = conn.execute(
            """
            SELECT 1
            FROM wanted_spawn_alert
            WHERE message_id = ?
            """,
            (message_id,),
        ).fetchone()
    return row is not None


def build_alert_message(spawn, matches, now):
    """Return the Discord message alerting on a spawn."""
    level_parts = [f"L{spawn.level}"]
    if spawn.gender is not None:
        level_parts.append(spawn.gender.value)
    parts = [
        f"**{spawn.pokemon_name}** {spawn.raw_iv}",
        build_reason(spawn, matches),
        f"CP {spawn.cp}",
        " ".join(level_parts),
        spawn.location,
    ]
    if spawn.despawn_time is not None:
        remaining_minutes_nb = int((spawn.despawn_time - now).total_seconds() // 60)
        parts.append(f"{remaining_minutes_nb} min left")
    # The angle brackets keep Discord from adding a preview.
    if spawn.coordinates_url is not None:
        parts.append(f"[coordinates](<{spawn.coordinates_url}>)")
    if spawn.donor_coordinates_url is not None:
        parts.append(f"[donor coordinates](<{spawn.donor_coordinates_url}>)")
    return " · ".join(parts)


def build_reason(spawn, matches):
    """Return what makes a spawn wanted: `Hundo for Metagross`, with a rank 1's level and CP."""
    reasons = []
    for match in matches:
        target_label = wanted_spawns_m.IV_TARGET_LABELS[match.iv_target]
        reason = f"{target_label} for {_build_match_name(spawn, match)}"
        if match.first_ranks:
            reason += f" ({'; '.join(map(_build_rank_text, match.first_ranks))})"
        # The forms a spawn may be of have the same name when it is not known.
        if reason not in reasons:
            reasons.append(reason)
    return ", ".join(reasons)


def _build_match_name(spawn, match):
    species_name, _, form_label = match.entry.name.partition(" (")
    if match.is_form_known or not form_label:
        return match.entry.name
    # The message may tell a part of the form: `Paldean Tauros`.
    if match.entry.dex_number == spawn.dex_number:
        species_name = spawn.pokemon_name
    return f"{species_name} (form not known)"


def _build_rank_text(first_rank):
    parts = [f"L{first_rank.level:g}", f"CP {first_rank.cp}"]
    if first_rank.scope in _RANK_SCOPE_LABELS:
        parts.append(_RANK_SCOPE_LABELS[first_rank.scope])
    return ", ".join(parts)


def record_alert(db_file_path, spawn, matches, alert_time):
    with db_m.db_conn(db_file_path) as conn:
        conn.execute(
            """
            INSERT INTO wanted_spawn_alert (
              message_id, name, reason, raw_iv, cp, level, gender, location,
              despawn_time, coordinates_url, donor_coordinates_url, alert_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                spawn.message_id,
                spawn.pokemon_name,
                build_reason(spawn, matches),
                spawn.raw_iv,
                spawn.cp,
                spawn.level,
                None if spawn.gender is None else spawn.gender.value,
                spawn.location,
                None if spawn.despawn_time is None else spawn.despawn_time.isoformat(),
                spawn.coordinates_url,
                spawn.donor_coordinates_url,
                alert_time.isoformat(),
            ),
        )


def delete_old_alerts(db_file_path, now, retention_duration=datetime.timedelta(days=7)):
    with db_m.db_conn(db_file_path) as conn:
        conn.execute(
            """
            DELETE FROM wanted_spawn_alert
            WHERE alert_time < ?
            """,
            ((now - retention_duration).isoformat(),),
        )


def _has_other_settings(config, session_config):
    """Tell whether the settings a session runs on have changed; channel names are not one."""
    return (
        config.is_enabled != session_config.is_enabled
        or config.client_id != session_config.client_id
        or config.channel_names.keys() != session_config.channel_names.keys()
    )


def save_is_enabled(db_file_path, is_enabled):
    with db_m.db_conn(db_file_path) as conn:
        conn.execute(
            """
            UPDATE discord_watch_config
            SET is_enabled = ?
            """,
            (int(is_enabled),),
        )


def save_client_id(db_file_path, client_id):
    with db_m.db_conn(db_file_path) as conn:
        conn.execute(
            """
            UPDATE discord_watch_config
            SET client_id = ?
            """,
            (client_id,),
        )


def save_heartbeat_webhook_url(cfg, webhook_url):
    """Set the webhook of the heartbeat, or None for no heartbeat.

    The heartbeat then starts a message of its own, since a webhook edits only
    the messages it has posted.
    """
    _save_heartbeat_message_id(cfg.db_file_path, None)
    secret_files_m.write_secret(
        cfg.discord_heartbeat_webhook_url_file_path, webhook_url or ""
    )


def parse_channel_reference(channel_reference):
    """Return the channel identifier in a channel's link, or typed alone."""
    match = _CHANNEL_REFERENCE_PATTERN.fullmatch(channel_reference.strip())
    if match is None:
        raise ValueError(f"Not a channel link or ID: '{channel_reference}'")
    return match["channel_id"]


def add_channel(db_file_path, channel_id):
    with db_m.db_conn(db_file_path) as conn:
        conn.execute(
            """
            INSERT INTO watched_channel (channel_id)
            VALUES (?)
            ON CONFLICT (channel_id) DO NOTHING
            """,
            (channel_id,),
        )


def delete_channel(db_file_path, channel_id):
    with db_m.db_conn(db_file_path) as conn:
        conn.execute(
            """
            DELETE FROM watched_channel
            WHERE channel_id = ?
            """,
            (channel_id,),
        )


def load_recent_alerts(db_file_path, alerts_nb=50):
    with db_m.db_conn(db_file_path) as conn:
        cursor = conn.execute(
            """
            SELECT
              alert_time, name, reason, raw_iv AS iv, cp, level, gender, location,
              despawn_time, coordinates_url, donor_coordinates_url
            FROM wanted_spawn_alert
            ORDER BY alert_time DESC
            LIMIT ?
            """,
            (alerts_nb,),
        )
        column_names = [column[0] for column in cursor.description]
        return [dict(zip(column_names, row, strict=True)) for row in cursor]
