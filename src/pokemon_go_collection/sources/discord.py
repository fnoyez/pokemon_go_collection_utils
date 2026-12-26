import urllib.error

from pokemon_go_collection.sources import http as http_m


def post_webhook_message(webhook_url, content):
    """Post `content` to the channel of a Discord webhook, mentioning nobody."""
    http_m.fetch_json(webhook_url, body=_build_message_body(content))


def _build_message_body(content):
    return {"content": content, "allowed_mentions": {"parse": []}}


def update_webhook_message(webhook_url, message_id, content, timeout_duration=10):
    """Make `content` the text of a message of the webhook, and return its identifier.

    A new message is posted when `message_id` is None, or that of a message
    that has been deleted. `timeout_duration` is in seconds.
    """
    body = _build_message_body(content)
    if message_id is not None:
        try:
            http_m.fetch_json(
                f"{webhook_url}/messages/{message_id}",
                body=body,
                method="PATCH",
                timeout_duration=timeout_duration,
            )
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
        else:
            return message_id
    # Discord returns the message, and so its identifier, only when asked to wait.
    message = http_m.fetch_json(
        f"{webhook_url}?wait=true", body=body, timeout_duration=timeout_duration
    )
    return message["id"]
