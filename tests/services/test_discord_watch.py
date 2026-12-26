import datetime
import textwrap
import types
import urllib.error
from contextlib import nullcontext as does_not_raise
from unittest.mock import patch

import pytest

from pokemon_go_collection import db as db_m
from pokemon_go_collection import migrate as migrate_m
from pokemon_go_collection import secret_files as secret_files_m
from pokemon_go_collection.services import discord_watch as discord_watch_m
from pokemon_go_collection.services import wanted_spawns as wanted_spawns_m
from pokemon_go_collection.sources import discord as discord_m
from pokemon_go_collection.sources import discord_rpc as discord_rpc_m
from pokemon_go_collection.sources import pokedex100 as pokedex100_m

WEBHOOK_URL = "https://discord.com/api/webhooks/1/token"
HEARTBEAT_WEBHOOK_URL = "https://discord.com/api/webhooks/2/token"
CHANNEL_ID = "283442329509953537"
OTHER_CHANNEL_ID = "717790953393487912"
SHELLOS_MESSAGE_CONTENT = (
    ":flag_mx: ***Shellos*** <a:422:396708403054903298> IV100 (A15/D15/S15) "
    "**CP446** **L16** (DSP in 20m) - *Coyoacan, Mexico City*"
)


@pytest.fixture
def cfg(tmp_path):
    """A watch turned on for one channel, looking for the hundo Metagross."""
    cfg = types.SimpleNamespace(
        db_file_path=tmp_path / "collection.sqlite",
        discord_webhook_url_file_path=tmp_path / "secrets" / "webhook",
        discord_heartbeat_webhook_url_file_path=tmp_path / "secrets" / "heartbeat",
        discord_rpc_access_token_file_path=tmp_path / "secrets" / "token",
    )
    migrate_m.init_db(cfg.db_file_path)
    with db_m.db_conn(cfg.db_file_path) as conn:
        conn.executemany(
            """
            INSERT INTO pokemon_entry (
              entry_id, dex_number, name, form_ids, region, is_variant,
              display_order, is_released
            )
            VALUES (?, ?, ?, '[]', 'Hoenn', 0, ?, 1)
            """,
            [("BELDUM", 374, "Beldum", 1), ("METAGROSS", 376, "Metagross", 2)],
        )
        conn.execute(
            """
            INSERT INTO pokemon_evolution (source_entry_id, target_entry_id)
            VALUES ('BELDUM', 'METAGROSS')
            """
        )
    wanted_spawns_m.save_wanted_spawn(
        cfg.db_file_path,
        wanted_spawns_m.WantedSpawn("METAGROSS", wanted_spawns_m.IvTarget.HUNDO),
    )
    secret_files_m.write_secret(cfg.discord_webhook_url_file_path, WEBHOOK_URL)
    discord_watch_m.save_client_id(cfg.db_file_path, "1586043677501817034")
    discord_watch_m.add_channel(cfg.db_file_path, CHANNEL_ID)
    discord_watch_m.save_is_enabled(cfg.db_file_path, True)
    return cfg


@pytest.fixture
def status():
    return discord_watch_m.DiscordWatchStatus()


@pytest.fixture
def posted_messages():
    """The messages the watch posts, which are not sent."""
    messages = []
    with patch.object(
        discord_m,
        "post_webhook_message",
        side_effect=lambda webhook_url, content: messages.append(content),
    ):
        yield messages


def test_handle_message_alerts_once(cfg, status, posted_messages):
    message = build_message()
    for _ in range(2):
        discord_watch_m.handle_message(cfg.db_file_path, WEBHOOK_URL, status, message)

    assert posted_messages == [
        "**Beldum** 15/15/15 · Hundo for Metagross · CP 446 · L16 · "
        "Coyoacan, Mexico City · 20 min left · "
        "[donor coordinates](<https://coord.example/v.1>)"
    ]
    (alert,) = discord_watch_m.load_recent_alerts(cfg.db_file_path)
    assert (alert["name"], alert["reason"]) == ("Beldum", "Hundo for Metagross")


def build_message(message_id="1", minutes_left_nb=20, content=None):
    if content is None:
        content = (
            ":flag_mx: ***Beldum*** <a:374:396708403054903298> IV100 (A15/D15/S15) "
            f"**CP446** **L16** (DSP in {minutes_left_nb}m30s) - *Coyoacan, Mexico City*"
        )
    return {
        "id": message_id,
        "channel_id": CHANNEL_ID,
        "content": content,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "embeds": [
            {"title": "Click for Donor coord", "url": "https://coord.example/v.1"}
        ],
    }


def test_handle_message_deletes_the_old_alerts(cfg, status, posted_messages):
    discord_watch_m.handle_message(
        cfg.db_file_path, WEBHOOK_URL, status, build_message(message_id="1")
    )
    with db_m.db_conn(cfg.db_file_path) as conn:
        conn.execute(
            """
            UPDATE wanted_spawn_alert
            SET alert_time = '2020-01-01T00:00:00+00:00'
            """
        )
    discord_watch_m.handle_message(
        cfg.db_file_path, WEBHOOK_URL, status, build_message(message_id="2")
    )
    assert len(discord_watch_m.load_recent_alerts(cfg.db_file_path)) == 1


def get_build_reason_test_data():
    entry = wanted_spawns_m.CatalogEntry("SERPERIOR", 497, "Serperior")
    without_best_buddy_rank = wanted_spawns_m.FirstRank(
        wanted_spawns_m.RankScope.WITHOUT_BEST_BUDDY, level=50.0, cp=2495
    )
    best_buddy_rank = wanted_spawns_m.FirstRank(
        wanted_spawns_m.RankScope.BEST_BUDDY, level=51.0, cp=2496
    )
    any_rank = wanted_spawns_m.FirstRank(
        wanted_spawns_m.RankScope.ANY, level=28.5, cp=1500
    )
    great_league = wanted_spawns_m.IvTarget.GREAT_LEAGUE
    ultra_league = wanted_spawns_m.IvTarget.ULTRA_LEAGUE
    test_cases = [
        {
            "id": "several-leagues",
            "matches": [
                wanted_spawns_m.WantedMatch(
                    entry, great_league, first_ranks=(any_rank,)
                ),
                wanted_spawns_m.WantedMatch(
                    entry, ultra_league, first_ranks=(best_buddy_rank,)
                ),
            ],
            "expected_output": (
                "Great League rank 1 for Serperior (L28.5, CP 1500), "
                "Ultra League rank 1 for Serperior (L51, CP 2496, as best buddy)"
            ),
        },
        {
            "id": "form-not-known",
            "matches": [
                wanted_spawns_m.WantedMatch(
                    wanted_spawns_m.CatalogEntry(
                        f"FORM_{form_label}", dex_number, name
                    ),
                    wanted_spawns_m.IvTarget.HUNDO,
                    is_form_known=False,
                )
                for form_label, dex_number, name in (
                    ("EAST", 422, "Shellos (East Sea)"),
                    ("WEST", 422, "Shellos (West Sea)"),
                    ("EVOLVED_EAST", 423, "Gastrodon (East Sea)"),
                    ("EVOLVED_WEST", 423, "Gastrodon (West Sea)"),
                )
            ],
            "expected_output": (
                "Hundo for Shellos (form not known), "
                "Hundo for Gastrodon (form not known)"
            ),
        },
        {
            "id": "two-levels",
            "matches": [
                wanted_spawns_m.WantedMatch(
                    entry,
                    ultra_league,
                    first_ranks=(without_best_buddy_rank, best_buddy_rank),
                ),
            ],
            "expected_output": (
                "Ultra League rank 1 for Serperior "
                "(L50, CP 2495, without best buddy; L51, CP 2496, as best buddy)"
            ),
        },
    ]

    return [
        pytest.param(
            test_case["matches"], test_case["expected_output"], id=test_case["id"]
        )
        for test_case in test_cases
    ]


@pytest.mark.parametrize("matches,expected_output", get_build_reason_test_data())
def test_build_reason(matches, expected_output):
    spawn = pokedex100_m.parse_spawn_message(
        build_message(content=SHELLOS_MESSAGE_CONTENT)
    )
    assert discord_watch_m.build_reason(spawn, matches) == expected_output


def test_handle_message_leaves_out_a_spawn_about_to_leave(cfg, status, posted_messages):
    discord_watch_m.handle_message(
        cfg.db_file_path, WEBHOOK_URL, status, build_message(minutes_left_nb=0)
    )
    assert posted_messages == []


def test_handle_message_does_not_record_an_alert_not_sent(cfg, status):
    with (
        patch.object(
            discord_m,
            "post_webhook_message",
            side_effect=urllib.error.URLError("no network"),
        ),
        pytest.raises(urllib.error.URLError),
    ):
        discord_watch_m.handle_message(
            cfg.db_file_path, WEBHOOK_URL, status, build_message()
        )
    assert discord_watch_m.load_recent_alerts(cfg.db_file_path) == []


def test_handle_message_reports_a_changed_format_once(cfg, status, posted_messages):
    for message_index in range(15):
        discord_watch_m.handle_message(
            cfg.db_file_path,
            WEBHOOK_URL,
            status,
            build_message(message_id=str(message_index), content="A new format"),
        )
    assert len(posted_messages) == 1
    assert "could not read the last 10 messages" in posted_messages[0]
    assert status.unreadable_messages_nb == 15


class FakeConnection:
    """The Discord client's side of a session: its answers, then its events."""

    def __init__(self, recent_messages, events, refused_channel_ids=()):
        self._recent_messages = recent_messages
        self._events = list(events)
        self._refused_channel_ids = refused_channel_ids

    def __enter__(self):
        return self

    def __exit__(self, *exception_info):
        pass

    def request(self, command, args, event=None):
        if args["channel_id"] in self._refused_channel_ids:
            raise discord_rpc_m.RpcError(f"{command} refused", code=4005)
        return {"name": "hundos", "messages": self._recent_messages}

    def receive_event(self, timeout_duration=None):
        event = self._events.pop(0)
        if isinstance(event, Exception):
            raise event
        return event


def test_loop_alerts_on_missed_then_new_messages(cfg, status, posted_messages):
    discord_watch_m.add_channel(cfg.db_file_path, OTHER_CHANNEL_ID)
    connection = FakeConnection(
        [build_message(message_id="1")],
        [
            None,
            {
                "evt": "MESSAGE_CREATE",
                "data": {"message": build_message(message_id="2")},
            },
            discord_rpc_m.RpcError("Connection closed by Discord"),
        ],
        refused_channel_ids=(OTHER_CHANNEL_ID,),
    )

    wait_durations = run_loop_once(cfg, status, connection)

    assert len(posted_messages) == 2
    assert status.state == discord_watch_m.WatchState.DISCONNECTED
    assert list(status.channel_errors) == [OTHER_CHANNEL_ID]
    assert wait_durations == [30]
    config = discord_watch_m.load_watch_config(cfg.db_file_path)
    assert config.channel_names == {CHANNEL_ID: "hundos", OTHER_CHANNEL_ID: None}


def run_loop_once(cfg, status, connection, log_in_error=None):
    """Run the watch until it waits before a new attempt, then stop it."""
    stop_event = types.SimpleNamespace(is_set=lambda: is_stopped[0])
    is_stopped = [False]
    wait_durations = []

    def stop(duration):
        wait_durations.append(duration)
        is_stopped[0] = True

    with (
        patch.object(discord_rpc_m, "find_socket_path"),
        patch.object(discord_rpc_m, "RpcConnection", return_value=connection),
        patch.object(discord_rpc_m, "log_in", side_effect=log_in_error),
        patch.object(status.wake_event, "wait", side_effect=stop),
    ):
        discord_watch_m.run_discord_watch_loop(cfg, status, stop_event)
    return wait_durations


def test_loop_waits_for_the_user_after_a_refused_authorization(
    cfg, status, posted_messages
):
    wait_durations = run_loop_once(
        cfg,
        status,
        FakeConnection([], []),
        log_in_error=discord_rpc_m.RpcAuthorizationError("access denied"),
    )
    assert status.state == discord_watch_m.WatchState.NOT_AUTHORIZED
    assert wait_durations == [None]


def test_loop_tells_the_missing_settings(cfg, status):
    discord_watch_m.delete_channel(cfg.db_file_path, CHANNEL_ID)
    run_loop_once(cfg, status, None)
    assert status.state == discord_watch_m.WatchState.INCOMPLETE
    assert status.note == "Missing: a channel"


def test_loop_connects_again_after_a_sleep(cfg, status, posted_messages):
    # Read when the session starts, then after each event.
    with patch.object(
        discord_watch_m, "_read_sleep_duration", side_effect=[100, 100, 3700]
    ):
        wait_durations = run_loop_once(
            cfg, status, FakeConnection([], [None, None, None])
        )
    assert status.state == discord_watch_m.WatchState.DISCONNECTED
    assert status.note == "The computer slept"
    assert wait_durations == [30]


def test_loop_posts_the_heartbeat_of_each_state(cfg, status, posted_messages):
    discord_watch_m.save_heartbeat_webhook_url(cfg, HEARTBEAT_WEBHOOK_URL)
    connection = FakeConnection(
        [build_message()],
        [None, None, discord_rpc_m.RpcError("Connection closed by Discord")],
    )
    with patch.object(
        discord_m, "update_webhook_message", return_value="7"
    ) as update_mock:
        run_loop_once(cfg, status, connection)

    # The second event comes less than a minute after the first.
    listening_call, disconnected_call = update_mock.call_args_list
    assert listening_call.args[:2] == (HEARTBEAT_WEBHOOK_URL, None)
    assert "Listening" in listening_call.args[2]
    assert "#hundos: 1 read, 0 not understood" in listening_call.args[2]
    assert disconnected_call.args[:2] == (HEARTBEAT_WEBHOOK_URL, "7")
    assert "Disconnected" in disconnected_call.args[2]


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(urllib.error.URLError("no network"), id="no-network"),
        pytest.param(ValueError("unknown url type"), id="invalid-webhook"),
    ],
)
def test_update_heartbeat_notes_a_failure(cfg, status, error):
    discord_watch_m.save_heartbeat_webhook_url(cfg, HEARTBEAT_WEBHOOK_URL)
    config = discord_watch_m.load_watch_config(cfg.db_file_path)
    with patch.object(discord_m, "update_webhook_message", side_effect=error):
        discord_watch_m.update_heartbeat(cfg, config, status)
    assert status.heartbeat_error == str(error)


def test_update_heartbeat_without_a_webhook(cfg, status):
    config = discord_watch_m.load_watch_config(cfg.db_file_path)
    with patch.object(discord_m, "update_webhook_message") as update_mock:
        discord_watch_m.update_heartbeat(cfg, config, status)
    update_mock.assert_not_called()


def test_build_heartbeat_message_when_listening(status):
    now = datetime.datetime.fromtimestamp(1_800_000_000, tz=datetime.timezone.utc)
    status.set_state(discord_watch_m.WatchState.LISTENING)
    status.channel_errors = {"3": "no access"}
    for message_id, minutes_nb, is_understood in (
        ("a", 20, True),
        ("b", 5, True),
        # Read again at a new connection.
        ("b", 5, True),
        ("c", 1, False),
    ):
        status.channel_activities["1"].record_message(
            message_id, now - datetime.timedelta(minutes=minutes_nb), is_understood
        )
    config = discord_watch_m.DiscordWatchConfig(
        is_enabled=True,
        client_id="9",
        channel_names={"1": "hundos", "2": None, "3": "rank1"},
    )

    assert (
        discord_watch_m.build_heartbeat_message(config, status, now)
        == textwrap.dedent(
            """
            🟢 **Listening** · updated <t:1800000000:R>
            Messages posted in the last 10 min:
            - #hundos: 2 read, 1 not understood, last one <t:1799999940:R>
            - #2: 0 read, 0 not understood, no message seen yet
            - #rank1: ⚠️ not listened to: no access
            """
        ).strip()
    )


def get_parse_channel_reference_test_data():
    test_cases = [
        {
            "id": "link",
            "channel_reference": (
                f"https://discord.com/channels/252776251708801024/{CHANNEL_ID}"
            ),
            "expected_output": CHANNEL_ID,
            "expectation": does_not_raise(),
        },
        {
            "id": "identifier",
            "channel_reference": f" {CHANNEL_ID} ",
            "expected_output": CHANNEL_ID,
            "expectation": does_not_raise(),
        },
        {
            "id": "name-raises",
            "channel_reference": "#hundos",
            "expected_output": None,
            "expectation": pytest.raises(ValueError),
        },
    ]

    return [
        pytest.param(
            test_case["channel_reference"],
            test_case["expected_output"],
            test_case["expectation"],
            id=test_case["id"],
        )
        for test_case in test_cases
    ]


@pytest.mark.parametrize(
    "channel_reference,expected_output,expectation",
    get_parse_channel_reference_test_data(),
)
def test_parse_channel_reference(channel_reference, expected_output, expectation):
    with expectation:
        actual_output = discord_watch_m.parse_channel_reference(channel_reference)
        assert actual_output == expected_output
