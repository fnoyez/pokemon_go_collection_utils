"""Probe whether the local Discord client passes on the messages of chosen channels.

Connects to the RPC server of the Discord desktop client running on this
computer, as https://docs.discord.com/developers/topics/rpc describes it, on
behalf of an application registered in the Discord developer portal. It only
reads: it lists servers and channels, and receives messages.

The application needs `http://localhost` among its OAuth2 redirects. The first
run opens an authorization prompt in Discord.

List the servers, then the channels of one, then listen to some of them:

    uv run python scripts/probe_discord_rpc.py --client-id ID
    uv run python scripts/probe_discord_rpc.py --client-id ID --guild-id ID
    uv run python scripts/probe_discord_rpc.py --client-id ID --channel-ids ID ID > messages.jsonl

Listening writes one JSON object per message to stdout, the recent messages
Discord returns for each channel first, until interrupted by Ctrl+C.
"""

import argparse
import base64
import collections
import enum
import getpass
import hashlib
import json
import logging
import os
import pathlib
import secrets
import socket
import struct
import urllib.error
import urllib.parse
import urllib.request
import uuid

from pokemon_go_collection import config as config_m
from pokemon_go_collection import logging_setup as logging_setup_m
from pokemon_go_collection import secret_files as secret_files_m

logger = logging.getLogger(__name__)

ACCESS_TOKEN_FILE_PATH = (
    config_m.DEFAULT_APP_HOME_FOLDER_PATH / "secrets" / "discord_rpc_access_token"
)
REDIRECT_URI = "http://localhost"
SCOPES = ["rpc", "messages.read"]
TOKEN_URL = "https://discord.com/api/oauth2/token"


class Opcode(enum.IntEnum):
    HANDSHAKE = 0
    FRAME = 1
    CLOSE = 2
    PING = 3
    PONG = 4


class RpcError(Exception):
    """An error Discord answered a command with, or closed the connection with."""


class RpcConnection:
    """A connection to the RPC server of the local Discord client."""

    def __init__(self, socket_path, client_id):
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._socket.connect(str(socket_path))
        self._reader = self._socket.makefile("rb")
        # The events received while waiting for the response to a command.
        self._pending_events = collections.deque()
        self._send(Opcode.HANDSHAKE, {"v": 1, "client_id": client_id})
        # The READY event, or an RpcError when the client ID is refused.
        self._receive()

    def request(self, command, args, event=None):
        """Send `command` and return the data of its response."""
        nonce = str(uuid.uuid4())
        payload = {"cmd": command, "args": args, "nonce": nonce}
        if event is not None:
            payload["evt"] = event
        self._send(Opcode.FRAME, payload)
        while True:
            response = self._receive()
            if response.get("nonce") != nonce:
                self._pending_events.append(response)
                continue
            if response.get("evt") == "ERROR":
                raise RpcError(f"{command} refused: {response['data']}")
            return response["data"]

    def receive_event(self):
        """Return the next event, waiting for one as long as it takes."""
        if self._pending_events:
            return self._pending_events.popleft()
        return self._receive()

    def _send(self, opcode, payload):
        content = json.dumps(payload).encode("utf-8")
        self._socket.sendall(struct.pack("<II", opcode, len(content)) + content)

    def _receive(self):
        while True:
            opcode, content_size = struct.unpack("<II", self._read(8))
            payload = json.loads(self._read(content_size))
            if opcode == Opcode.PING:
                self._send(Opcode.PONG, payload)
            elif opcode == Opcode.CLOSE:
                raise RpcError(f"Connection closed by Discord: {payload}")
            else:
                return payload

    def _read(self, size):
        content = self._reader.read(size)
        if len(content) < size:
            raise RpcError("Connection closed by Discord without a reason")
        return content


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
    parser.add_argument(
        "--ask-client-secret",
        action="store_true",
        help="ask for the application's client secret, if Discord requires it",
    )
    args = parser.parse_args()

    logging_setup_m.setup_logging(logging_level=logging.INFO)
    client_secret = None
    if args.ask_client_secret:
        client_secret = getpass.getpass("Client secret: ")

    try:
        connection = RpcConnection(find_socket_path(), args.client_id)
        logger.info("Connected to the Discord client")
        log_in(
            connection,
            args.client_id,
            client_secret,
            SCOPES,
            REDIRECT_URI,
            TOKEN_URL,
            ACCESS_TOKEN_FILE_PATH,
        )
        if args.channel_ids is not None:
            for message_event in listen_to_channels(connection, args.channel_ids):
                # Flushed so that a redirected output is complete at any time.
                print(json.dumps(message_event, ensure_ascii=False), flush=True)
        elif args.guild_id is not None:
            channels = connection.request("GET_CHANNELS", {"guild_id": args.guild_id})
            for channel in channels["channels"]:
                print(f"{channel['id']}  type {channel['type']}  {channel['name']}")
        else:
            for guild in connection.request("GET_GUILDS", {})["guilds"]:
                print(f"{guild['id']}  {guild['name']}")
    except RpcError as error:
        raise SystemExit(f"Discord error: {error}")
    except KeyboardInterrupt:
        logger.info("Stopped")


def find_socket_path():
    """Return the path of the Discord client's socket, in the first folder having one."""
    for variable_name in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP"):
        if variable_name in os.environ:
            folder_path = pathlib.Path(os.environ[variable_name])
            socket_paths = sorted(folder_path.glob("discord-ipc-*"))
            if socket_paths:
                return socket_paths[0]
    socket_paths = sorted(pathlib.Path("/tmp").glob("discord-ipc-*"))
    if not socket_paths:
        raise SystemExit("No Discord client found: is the desktop app running?")
    return socket_paths[0]


def log_in(
    connection,
    client_id,
    client_secret,
    scopes,
    redirect_uri,
    token_url,
    access_token_file_path,
):
    """Authenticate `connection`, with the saved access token or else a new one."""
    access_token = secret_files_m.read_secret(access_token_file_path)
    if access_token is not None:
        try:
            authentication = connection.request(
                "AUTHENTICATE", {"access_token": access_token}
            )
        except RpcError as error:
            # Removed so that the next run starts afresh, should Discord have
            # closed this connection.
            access_token_file_path.unlink()
            logger.warning(f"Saved access token not accepted: {error}")
        else:
            logger.info(f"Logged in, with the scopes {authentication['scopes']}")
            return

    logger.info("Approve the authorization prompt in the Discord window")
    code_verifier = secrets.token_urlsafe(32)
    code_challenge = base64.urlsafe_b64encode(
        hashlib.sha256(code_verifier.encode("ascii")).digest()
    )
    authorization = connection.request(
        "AUTHORIZE",
        {
            "client_id": client_id,
            "scopes": scopes,
            "code_challenge": code_challenge.decode("ascii").rstrip("="),
            "code_challenge_method": "S256",
        },
    )
    access_token = exchange_code(
        token_url,
        client_id,
        client_secret,
        redirect_uri,
        code_verifier,
        authorization["code"],
    )
    authentication = connection.request("AUTHENTICATE", {"access_token": access_token})
    secret_files_m.write_secret(access_token_file_path, access_token)
    logger.info(f"Logged in, with the scopes {authentication['scopes']}")


def exchange_code(
    token_url, client_id, client_secret, redirect_uri, code_verifier, code
):
    """Return the access token Discord gives for an authorization code."""
    fields = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "code": code,
        "code_verifier": code_verifier,
        "redirect_uri": redirect_uri,
    }
    if client_secret is not None:
        fields["client_secret"] = client_secret
    request = urllib.request.Request(
        token_url,
        data=urllib.parse.urlencode(fields).encode("ascii"),
        # Discord's API refuses urllib's own User-Agent.
        headers={"User-Agent": "DiscordBot (http://localhost, 0.1)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)["access_token"]
    except urllib.error.HTTPError as error:
        content = error.read().decode("utf-8", errors="replace")
        raise RpcError(f"Token exchange refused ({error.code}): {content}")


def listen_to_channels(connection, channel_ids):
    """Yield the recent messages of the channels, then the new ones as they come."""
    for channel_id in channel_ids:
        try:
            channel = connection.request("GET_CHANNEL", {"channel_id": channel_id})
        except RpcError as error:
            # Receiving new messages may be allowed where reading the channel is not.
            logger.warning(f"Channel {channel_id} not readable: {error}")
        else:
            messages = channel.get("messages", [])
            logger.info(f"#{channel['name']}: {len(messages)} recent messages")
            for message in messages:
                yield {"kind": "recent", "channel_id": channel_id, "message": message}
        connection.request(
            "SUBSCRIBE", {"channel_id": channel_id}, event="MESSAGE_CREATE"
        )
        logger.info(f"Listening to channel {channel_id}")

    while True:
        event = connection.receive_event()
        if event.get("evt") == "MESSAGE_CREATE":
            data = event["data"]
            logger.info(f"New message: {data['message'].get('content')!r}")
            yield {
                "kind": "new",
                "channel_id": data["channel_id"],
                "message": data["message"],
            }


if __name__ == "__main__":
    main()
