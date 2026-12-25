"""List the servers and channels of the local Discord client, and capture messages.

Captured messages are what a parser for a new kind of channel is written from.
List the servers, then the channels of one, then listen to some of them:

    uv run python scripts/probe_discord_rpc.py --client-id ID
    uv run python scripts/probe_discord_rpc.py --client-id ID --guild-id ID
    uv run python scripts/probe_discord_rpc.py --client-id ID --channel-ids ID ID > messages.jsonl

Listening writes one JSON object per message to stdout, the recent messages
Discord returns for each channel first, until interrupted by Ctrl+C.
"""

import argparse
import json
import logging

from pokemon_go_collection import config as config_m
from pokemon_go_collection import logging_setup as logging_setup_m
from pokemon_go_collection.sources import discord_rpc as discord_rpc_m

logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Read messages through the local Discord client",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--client-id", required=True, help="the application's ID in the portal"
    )
    target_group = parser.add_mutually_exclusive_group()
    target_group.add_argument("--guild-id", help="list the channels of this server")
    target_group.add_argument(
        "--channel-ids", nargs="+", help="listen to the messages of these channels"
    )
    args = parser.parse_args()

    logging_setup_m.setup_logging(logging_level=logging.INFO)
    cfg = config_m.load_config(
        config_m.DEFAULT_APP_HOME_FOLDER_PATH,
        config_m.DEFAULT_BACKUP_FOLDER_PATH,
        config_m.REPOSITORY_FOLDER_PATH,
    )
    try:
        with discord_rpc_m.RpcConnection(
            discord_rpc_m.find_socket_path(), args.client_id
        ) as connection:
            discord_rpc_m.log_in(
                connection,
                args.client_id,
                cfg.discord_rpc_access_token_file_path,
                lambda: logger.info("Approve the prompt in the Discord window"),
            )
            if args.channel_ids is not None:
                for message_event in listen_to_channels(connection, args.channel_ids):
                    # Flushed so that a redirected output is complete at any time.
                    print(json.dumps(message_event, ensure_ascii=False), flush=True)
            elif args.guild_id is not None:
                channels = connection.request(
                    "GET_CHANNELS", {"guild_id": args.guild_id}
                )
                for channel in channels["channels"]:
                    print(f"{channel['id']}  type {channel['type']}  {channel['name']}")
            else:
                for guild in connection.request("GET_GUILDS", {})["guilds"]:
                    print(f"{guild['id']}  {guild['name']}")
    except discord_rpc_m.RpcError as error:
        raise SystemExit(f"Discord error: {error}")
    except KeyboardInterrupt:
        logger.info("Stopped")


def listen_to_channels(connection, channel_ids):
    """Yield the recent messages of the channels, then the new ones as they come."""
    for channel_id in channel_ids:
        channel = connection.request("GET_CHANNEL", {"channel_id": channel_id})
        for message in channel["messages"]:
            yield {"kind": "recent", "channel_id": channel_id, "message": message}
        connection.request(
            "SUBSCRIBE", {"channel_id": channel_id}, event="MESSAGE_CREATE"
        )
        logger.info(f"Listening to #{channel['name']}")

    while True:
        event = connection.receive_event()
        if event["evt"] == "MESSAGE_CREATE":
            data = event["data"]
            logger.info(f"New message: {data['message']['content']!r}")
            yield {
                "kind": "new",
                "channel_id": data["channel_id"],
                "message": data["message"],
            }


if __name__ == "__main__":
    main()
