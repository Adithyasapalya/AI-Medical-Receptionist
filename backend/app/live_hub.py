"""Live Connect style RFC-6455 WebSocket hub using Python stdlib only."""

from __future__ import annotations

import json
import socket
import struct
import threading
from collections import defaultdict
from typing import Any


class LiveConnectHub:
    """Thread-safe channel hub for targeted chat & reception broadcast updates."""

    def __init__(self) -> None:
        self._channels: dict[str, set[socket.socket]] = defaultdict(set)
        self._lock = threading.Lock()

    def register(self, channel: str, sock: socket.socket) -> None:
        with self._lock:
            self._channels[channel].add(sock)

    def unregister(self, channel: str, sock: socket.socket) -> None:
        with self._lock:
            self._channels[channel].discard(sock)

    @staticmethod
    def _encode_ws_text(text: str) -> bytes:
        payload = text.encode("utf-8")
        length = len(payload)
        header = bytearray([0x81])
        if length < 126:
            header.append(length)
        elif length < 65536:
            header.append(126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(127)
            header.extend(struct.pack("!Q", length))
        return bytes(header) + payload

    def publish(self, channel: str, event: str, payload: dict[str, Any]) -> None:
        with self._lock:
            targets = list(self._channels.get(channel, set()))
        if not targets:
            return
        frame = self._encode_ws_text(json.dumps({"channel": channel, "event": event, "data": payload}))
        dead: list[socket.socket] = []
        for sock in targets:
            try:
                sock.sendall(frame)
            except Exception:
                dead.append(sock)
        if dead:
            with self._lock:
                for sock in dead:
                    self._channels[channel].discard(sock)

    def broadcast_reception(self, event: str, payload: dict[str, Any]) -> None:
        self.publish("reception", event, payload)


live_hub = LiveConnectHub()
