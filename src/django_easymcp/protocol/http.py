"""Version selection and header checks for the JSON branch of Streamable HTTP."""

from base64 import b64decode

from .jsonrpc import Message, ProtocolError

CURRENT = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26")
SUPPORTED = (CURRENT, *LEGACY)
VERSION = "io.modelcontextprotocol/protocolVersion"
CAPABILITIES = "io.modelcontextprotocol/clientCapabilities"
SERVER_INFO = "io.modelcontextprotocol/serverInfo"


def _decode_name(value):
    if value.startswith("=?base64?") and value.endswith("?="):
        try:
            return b64decode(value[9:-2], validate=True).decode("utf-8")
        except ValueError:
            raise ProtocolError(-32020, "Malformed Mcp-Name header") from None
    return value


def protocol_version(headers, message: Message) -> str:
    """A legacy fallback cannot override modern metadata in the body."""
    meta = message.params.get("_meta", {})
    version = headers.get("MCP-Protocol-Version")
    method = headers.get("Mcp-Method")
    name = headers.get("Mcp-Name")
    modern = (
        version == CURRENT
        or VERSION in meta
        or CAPABILITIES in meta
        or message.method == "server/discover"
    )

    if modern and version is None:
        raise ProtocolError(-32020, "Missing MCP-Protocol-Version header")
    if version is None:
        # The March 2025 revision predates the version header.
        version = LEGACY[-1]
    if VERSION in meta and meta[VERSION] != version:
        raise ProtocolError(-32020, "Protocol version mismatch")
    if version not in SUPPORTED:
        raise ProtocolError(
            -32022,
            "Unsupported protocol version",
            data={"requested": version, "supported": SUPPORTED},
        )
    if modern and version != CURRENT:
        raise ProtocolError(-32020, "Modern metadata requires a matching protocol version")
    if modern and (not isinstance(meta.get(CAPABILITIES), dict) or VERSION not in meta):
        raise ProtocolError(-32602, "Missing or invalid protocol metadata")
    if (modern or method is not None) and method != message.method:
        raise ProtocolError(-32020, "Missing or mismatched Mcp-Method header")
    if name is not None or (
        modern and message.method in {"tools/call", "prompts/get", "resources/read"}
    ):
        key = "uri" if message.method == "resources/read" else "name"
        if not name or _decode_name(name) != message.params.get(key):
            raise ProtocolError(-32020, "Missing or mismatched Mcp-Name header")
    return version
