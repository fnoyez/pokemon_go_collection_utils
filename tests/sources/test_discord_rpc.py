import json
import socket
import struct
import threading
from unittest.mock import patch

import pytest

from pokemon_go_collection import secret_files as secret_files_m
from pokemon_go_collection.sources import discord_rpc as discord_rpc_m


class FakeClient:
    """A Discord client answering each command by `answers`, a function of its payload.

    An answer is the response's data, or an RpcError to refuse the command with.
    """

    def __init__(self, socket_path, answers):
        self.commands = []
        self._answers = answers
        self._server = socket.socket(socket.AF_UNIX)
        self._server.bind(str(socket_path))
        self._server.listen()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        connection, _ = self._server.accept()
        reader = connection.makefile("rb")
        while header := reader.read(8):
            opcode, content_size = struct.unpack("<II", header)
            payload = json.loads(reader.read(content_size))
            if opcode == discord_rpc_m.Opcode.HANDSHAKE:
                self._send(connection, {"evt": "READY"})
                continue
            self.commands.append((payload["cmd"], payload["args"]))
            # An event comes before the response, as may happen.
            self._send(connection, {"evt": "EARLY"})
            answer = self._answers(payload)
            if isinstance(answer, discord_rpc_m.RpcError):
                response = {
                    "evt": "ERROR",
                    "data": {"code": answer.code, "message": str(answer)},
                }
            else:
                response = {"data": answer}
            self._send(connection, {**response, "nonce": payload["nonce"]})

    def _send(self, connection, payload):
        content = json.dumps(payload).encode("utf-8")
        connection.sendall(
            struct.pack("<II", discord_rpc_m.Opcode.FRAME, len(content)) + content
        )


def test_request_keeps_the_events_received_meanwhile(tmp_path):
    socket_path = tmp_path / "discord-ipc-0"
    FakeClient(socket_path, lambda payload: {"name": "hundos"})
    with discord_rpc_m.RpcConnection(socket_path, "1") as connection:
        assert connection.request("GET_CHANNEL", {}) == {"name": "hundos"}
        assert connection.receive_event(timeout_duration=1) == {"evt": "EARLY"}
        assert connection.receive_event(timeout_duration=0) is None


def test_log_in_renews_an_expired_token_silently(tmp_path):
    secret_files_m.write_secret(tmp_path / "secrets" / "token", "old-token")

    def answer(payload):
        if payload["args"].get("access_token") == "old-token":
            return discord_rpc_m.RpcError("Invalid access token", code=4009)
        return {"code": "code"}

    assert log_in(tmp_path, answer) == (
        ["AUTHENTICATE", "AUTHORIZE", "AUTHENTICATE"],
        "new-token",
        0,
    )


def log_in(tmp_path, answers):
    """Log in to a fake client; return its commands, the saved token and the approvals asked."""
    socket_path = tmp_path / "discord-ipc-0"
    token_file_path = tmp_path / "secrets" / "token"
    client = FakeClient(socket_path, answers)
    approvals = []
    with (
        patch.object(discord_rpc_m, "_exchange_code", return_value="new-token"),
        discord_rpc_m.RpcConnection(socket_path, "1") as connection,
    ):
        discord_rpc_m.log_in(
            connection, "1", token_file_path, lambda: approvals.append(True)
        )
    command_names = [command_name for command_name, _ in client.commands]
    return command_names, secret_files_m.read_secret(token_file_path), len(approvals)


def test_log_in_asks_for_the_approval_when_needed(tmp_path):
    def answer(payload):
        if payload["args"].get("prompt") == "none":
            return discord_rpc_m.RpcError("Consent required", code=5000)
        return {"code": "code"}

    assert log_in(tmp_path, answer) == (
        ["AUTHORIZE", "AUTHORIZE", "AUTHENTICATE"],
        "new-token",
        1,
    )


def test_log_in_keeps_the_token_on_another_error(tmp_path):
    secret_files_m.write_secret(tmp_path / "secrets" / "token", "old-token")
    with pytest.raises(discord_rpc_m.RpcError):
        log_in(tmp_path, lambda payload: discord_rpc_m.RpcError("Unknown", code=1000))
    assert secret_files_m.read_secret(tmp_path / "secrets" / "token") == "old-token"


def test_log_in_does_not_ask_for_the_approval_after_a_lost_connection(tmp_path):
    with pytest.raises(discord_rpc_m.RpcError) as error_info:
        log_in(tmp_path, lambda payload: discord_rpc_m.RpcError("Connection lost"))
    assert not isinstance(error_info.value, discord_rpc_m.RpcAuthorizationError)


def test_log_in_raises_when_the_approval_is_refused(tmp_path):
    with pytest.raises(discord_rpc_m.RpcAuthorizationError):
        log_in(tmp_path, lambda payload: discord_rpc_m.RpcError("Denied", code=5000))
