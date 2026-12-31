"""Stateless Django MCP endpoint with per-request tool authorization."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connections, transaction
from django.http import HttpResponse, HttpResponseNotAllowed, JsonResponse

from ..errors import ToolError
from .http import CURRENT, LEGACY, SERVER_INFO, SUPPORTED, protocol_version
from .jsonrpc import Message, ProtocolError

if TYPE_CHECKING:
    from ..core import Operation

logger = logging.getLogger(__name__)
_TOOL_NAME = re.compile(r"[a-zA-Z0-9_.-]{1,128}")
# The set of visible tools can change between requests, even for the same user.
_NO_CACHE = {"cacheScope": "private", "ttlMs": 0}


def _check_schema(node):
    if isinstance(node, dict):
        if "x-mcp-header" in node:
            raise ImproperlyConfigured("Tool parameter header mirroring is not supported.")
        for child in node.values():
            _check_schema(child)
    elif isinstance(node, list):
        for child in node:
            _check_schema(child)


def _result(value):
    if value is None:
        return {"isError": False, "content": []}
    result = {"isError": False}
    if isinstance(value, str):
        text = value
    else:
        # Serialize inside the savepoint so an invalid response fails with its tool.
        text = json.dumps(value, cls=DjangoJSONEncoder, allow_nan=False, separators=(",", ":"))
        if isinstance(value, dict):
            result["structuredContent"] = json.loads(text)
    result["content"] = [{"type": "text", "text": text}]
    return result


@dataclass(frozen=True)
class Tool:
    operation: Operation
    allowed: Callable

    def definition(self):
        op = self.operation
        return {
            "name": op.name,
            "description": op.description,
            "inputSchema": op.schema,
            "annotations": {"readOnlyHint": op.read_only},
        }

    def call(self, request, arguments):
        try:
            with ExitStack() as stack:
                # When ATOMIC_REQUESTS is active, a converted error response would
                # otherwise commit changes made before the tool raised.
                for conn in connections.all(initialized_only=True):
                    if conn.in_atomic_block:
                        stack.enter_context(transaction.atomic(using=conn.alias))
                return _result(self.operation.invoke(request, arguments))
        except ToolError as exc:
            message = str(exc)
        except Exception:
            # Never include arguments, credentials or the original exception text.
            logger.error("MCP tool %s failed", self.operation.name)
            message = "Tool execution failed."
        return {"isError": True, "content": [{"type": "text", "text": message}]}


class Server:
    def __init__(self, name, version, instructions):
        self.info = {"name": name, "version": version}
        self.capabilities = {"tools": {}}
        self.instructions = instructions
        self.tools: dict[str, Tool] = {}

    def add(self, operation: Operation, allowed: Callable):
        name = operation.name
        if not isinstance(name, str) or not _TOOL_NAME.fullmatch(name):
            raise ImproperlyConfigured(f"Invalid tool name: {name!r}.")
        if name in self.tools:
            raise ImproperlyConfigured(f"Tool {name!r} is already registered.")
        _check_schema(operation.schema)
        self.tools[name] = Tool(operation, allowed)

    def __call__(self, request):
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        request_id = None
        try:
            if request.content_type != "application/json":
                raise ProtocolError(-32600, "Expected application/json", status=415)
            msg = Message.parse(request.body)
            request_id = msg.id
            msg.validate()
            version = protocol_version(request.headers, msg)
            if msg.id is None:
                return HttpResponse(status=202)
            result = self._dispatch(request, msg, version)
            if version == CURRENT:
                result.update(resultType="complete", _meta={SERVER_INFO: self.info})
            return JsonResponse(
                {"jsonrpc": "2.0", "id": msg.id, "result": result},
                json_dumps_params={"allow_nan": False},
            )
        except ProtocolError as exc:
            return JsonResponse(
                {"jsonrpc": "2.0", "id": request_id, "error": exc.error}, status=exc.status
            )

    def _dispatch(self, request, msg, version):
        if msg.method == "server/discover":
            return self._describe(supportedVersions=SUPPORTED, **_NO_CACHE)
        if version in LEGACY:
            if msg.method == "initialize":
                requested = msg.params.get("protocolVersion")
                if not isinstance(requested, str):
                    raise ProtocolError(-32602, "Missing protocolVersion")
                chosen = requested if requested in LEGACY else LEGACY[0]
                return self._describe(protocolVersion=chosen, serverInfo=self.info)
            if msg.method == "ping":
                return {}
        if msg.method == "tools/list":
            if msg.params.get("cursor") is not None:
                raise ProtocolError(-32602, "Invalid cursor")
            visible = [
                tool.definition() for tool in self.tools.values() if self._permitted(tool, request)
            ]
            return {"tools": visible, **(_NO_CACHE if version == CURRENT else {})}
        if msg.method == "tools/call":
            return self._call(request, msg.params)
        # Handshake-era HTTP clients interpret 404 as an expired session.
        raise ProtocolError(-32601, "Method not found", status=404 if version == CURRENT else 200)

    def _describe(self, **fields):
        if self.instructions is not None:
            fields["instructions"] = self.instructions
        return {"capabilities": self.capabilities, **fields}

    @staticmethod
    def _permitted(tool, request):
        try:
            return tool.allowed(request)
        except PermissionDenied:
            return False

    def _call(self, request, params):
        name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(arguments, dict):
            raise ProtocolError(-32602, "Expected a tool name and object arguments", status=200)
        tool = self.tools.get(name)
        if tool is None or not self._permitted(tool, request):
            # Hidden tools and unregistered names are indistinguishable.
            raise ProtocolError(-32602, "Unknown tool", status=200)
        return tool.call(request, arguments)
