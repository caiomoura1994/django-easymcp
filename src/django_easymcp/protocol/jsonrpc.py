"""Strict, single-message JSON-RPC envelopes used by MCP."""

import json
import math
from dataclasses import dataclass


class ProtocolError(Exception):
    """An error fit for the JSON-RPC error envelope, separate from tool failures."""

    def __init__(self, code, message, *, status=400, data=None):
        super().__init__(message)
        self.status = status
        self.error = {"code": code, "message": message}
        if data is not None:
            self.error["data"] = data


def _object(pairs):
    # Never let two parsers disagree on the effective method, identity or arguments.
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError
    return result


@dataclass(frozen=True, slots=True)
class Message:
    id: str | int | None
    method: str
    params: dict

    @classmethod
    def parse(cls, body: bytes):
        try:
            obj = json.loads(
                body.decode("utf-8"),
                object_pairs_hook=_object,
                parse_float=_number,
                parse_constant=_number,
            )
        except (ValueError, RecursionError):
            raise ProtocolError(-32700, "Parse error") from None

        if (
            not isinstance(obj, dict)
            or obj.get("jsonrpc") != "2.0"
            or not isinstance(obj.get("method"), str)
            or not obj["method"]
            or "result" in obj
            or "error" in obj
            or ("id" in obj and type(obj["id"]) not in (int, str))
        ):
            raise ProtocolError(-32600, "Invalid request")
        return cls(obj.get("id"), obj["method"], obj.get("params", {}))

    def validate(self):
        # A missing id must never turn a tool call into a fire-and-forget write.
        if self.method.startswith("notifications/") != (self.id is None):
            raise ProtocolError(-32600, "Invalid request")
        if not isinstance(self.params, dict) or not isinstance(self.params.get("_meta", {}), dict):
            raise ProtocolError(-32602, "Expected object parameters")
