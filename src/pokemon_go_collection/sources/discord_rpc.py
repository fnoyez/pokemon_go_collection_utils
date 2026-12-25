"""The RPC server of the local Discord client, which receives messages on its user's behalf.

https://docs.discord.com/developers/topics/rpc describes it. An application of
the Discord developer portal connects to it, once the user has authorized it;
until Discord approves the application, only its owner and testers may. It needs
`http://localhost` among its OAuth2 redirects.
"""

import base64
import collections
import enum
import hashlib
import json
import logging
import os
import pathlib
import secrets
import select
import socket
import struct
import urllib.error
import urllib.parse
import urllib.request
import uuid

from pokemon_go_collection import secret_files as secret_files_m

logger = logging.getLogger(__name__)

# What the application registers and asks for, and Discord's own address and
# error code: declarations, which the functions below read directly.
_REDIRECT_URI = "http://localhost"
_SCOPES = ("rpc", "messages.read")
_TOKEN_URL = "https://discord.com/api/oauth2/token"
_INVALID_TOKEN_CODE = 4009


class Opcode(enum.IntEnum):
    HANDSHAKE = 0
    FRAME = 1
    CLOSE = 2
    PING = 3
    PONG = 4


class RpcError(Exception):
    """An error of the Discord client, with its code when it gives one."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class RpcAuthorizationError(RpcError):
    """The user, or Discord, did not authorize the application."""


class RpcConnection:
    """A connection to the RPC server of the local Discord client."""

    def __init__(self, socket_path, client_id):
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        # The events received while waiting for the response to a command.
        self._pending_events = collections.deque()
        try:
            self._socket.connect(str(socket_path))
            self._send(Opcode.HANDSHAKE, {"v": 1, "client_id": client_id})
            # The READY event, or an RpcError when the client ID is refused.
            self._receive()
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exception_info):
        self.close()

    def close(self):
        self._socket.close()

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
                error = response["data"]
                raise RpcError(
                    f"{command} refused: {error.get('message')} ({error.get('code')})",
                    code=error.get("code"),
                )
            return response["data"]

    def receive_event(self, timeout_duration=None):
        """Return the next event, or None when none comes in time.

        `timeout_duration` is in seconds; None waits as long as it takes.
        """
        if self._pending_events:
            return self._pending_events.popleft()
        readable_sockets, _, _ = select.select([self._socket], [], [], timeout_duration)
        return self._receive() if readable_sockets else None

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
                raise RpcError(
                    f"Connection closed by Discord: {payload.get('message')}",
                    code=payload.get("code"),
                )
            else:
                return payload

    def _read(self, size):
        # Read without a buffer of our own, so that `select` sees every byte
        # not read yet.
        content = b""
        while len(content) < size:
            chunk = self._socket.recv(size - len(content))
            if not chunk:
                raise RpcError("Connection closed by Discord")
            content += chunk
        return content


def find_socket_path():
    """Return the path of the Discord client's socket, in the first folder having one."""
    folder_paths = [
        pathlib.Path(os.environ[variable_name])
        for variable_name in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP")
        if variable_name in os.environ
    ]
    for folder_path in [*folder_paths, pathlib.Path("/tmp")]:
        socket_paths = sorted(folder_path.glob("discord-ipc-*"))
        if socket_paths:
            return socket_paths[0]
    raise RpcError("The Discord desktop app is not running")


def log_in(connection, client_id, access_token_file_path, announce_approval):
    """Authenticate `connection`, with the saved access token or else a new one.

    An application the user has authorized before gets a new token without
    asking. Otherwise Discord opens a prompt, which this waits for the answer
    to, after calling `announce_approval`. Raises RpcAuthorizationError when the
    authorization is not given.
    """
    access_token = secret_files_m.read_secret(access_token_file_path)
    if access_token is not None:
        try:
            connection.request("AUTHENTICATE", {"access_token": access_token})
        except RpcError as error:
            # Any other error, such as an unreachable network, says nothing of
            # the token.
            if error.code != _INVALID_TOKEN_CODE:
                raise
            logger.info("The saved Discord access token has expired")
        else:
            return

    try:
        access_token = _authorize(connection, client_id, prompt="none")
    except RpcError as error:
        # Without a code, it is the connection or the token exchange that failed.
        if error.code is None:
            raise
        logger.info(f"Discord asks for the user's approval: {error}")
        announce_approval()
        try:
            access_token = _authorize(connection, client_id)
        except RpcError as interactive_error:
            if interactive_error.code is None:
                raise
            raise RpcAuthorizationError(
                str(interactive_error), code=interactive_error.code
            ) from interactive_error
    connection.request("AUTHENTICATE", {"access_token": access_token})
    secret_files_m.write_secret(access_token_file_path, access_token)


def _authorize(connection, client_id, prompt=None):
    """Return a new access token; `prompt` is Discord's argument of that name."""
    code_verifier = secrets.token_urlsafe(32)
    code_challenge = base64.urlsafe_b64encode(
        hashlib.sha256(code_verifier.encode("ascii")).digest()
    )
    args = {
        "client_id": client_id,
        "scopes": list(_SCOPES),
        "code_challenge": code_challenge.decode("ascii").rstrip("="),
        "code_challenge_method": "S256",
    }
    if prompt is not None:
        args["prompt"] = prompt
    authorization = connection.request("AUTHORIZE", args)
    return _exchange_code(client_id, code_verifier, authorization["code"])


def _exchange_code(client_id, code_verifier, code):
    """Return the access token Discord gives for an authorization code."""
    request = urllib.request.Request(
        _TOKEN_URL,
        data=urllib.parse.urlencode(
            {
                "grant_type": "authorization_code",
                "client_id": client_id,
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": _REDIRECT_URI,
            }
        ).encode("ascii"),
        # Discord's API refuses urllib's own User-Agent.
        headers={"User-Agent": "DiscordBot (http://localhost, 0.1)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)["access_token"]
    except urllib.error.HTTPError as error:
        content = error.read().decode("utf-8", errors="replace")
        raise RpcError(f"Token exchange refused ({error.code}): {content}") from error
