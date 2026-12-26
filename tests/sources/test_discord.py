import urllib.error
from unittest.mock import patch

import pytest

from pokemon_go_collection.sources import discord as discord_m
from pokemon_go_collection.sources import http as http_m

WEBHOOK_URL = "https://discord.com/api/webhooks/1/token"


def test_update_webhook_message_posts_the_first():
    with patch.object(http_m, "fetch_json", return_value={"id": "7"}) as fetch_mock:
        assert discord_m.update_webhook_message(WEBHOOK_URL, None, "text") == "7"
    (call,) = fetch_mock.call_args_list
    assert call.args == (f"{WEBHOOK_URL}?wait=true",)


def test_update_webhook_message_edits_the_next():
    with patch.object(http_m, "fetch_json", return_value={"id": "7"}) as fetch_mock:
        assert discord_m.update_webhook_message(WEBHOOK_URL, "7", "text") == "7"
    (call,) = fetch_mock.call_args_list
    assert call.args == (f"{WEBHOOK_URL}/messages/7",)
    assert call.kwargs["method"] == "PATCH"


def test_update_webhook_message_replaces_a_deleted_one():
    with patch.object(
        http_m, "fetch_json", side_effect=[build_http_error(404), {"id": "8"}]
    ):
        assert discord_m.update_webhook_message(WEBHOOK_URL, "7", "text") == "8"


def build_http_error(code):
    return urllib.error.HTTPError(WEBHOOK_URL, code, "refused", None, None)


def test_update_webhook_message_posts_no_other_when_refused():
    with (
        patch.object(
            http_m, "fetch_json", side_effect=build_http_error(429)
        ) as fetch_mock,
        pytest.raises(urllib.error.HTTPError),
    ):
        discord_m.update_webhook_message(WEBHOOK_URL, "7", "text")
    assert fetch_mock.call_count == 1
