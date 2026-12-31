"""Exceptions whose messages are safe to show to an MCP client."""


class ToolError(Exception):
    """Raise inside a tool to return a user-facing execution error."""
