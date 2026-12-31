from orders.services import stock

from django_easymcp import MCP, MCPContext

mcp = MCP("Little Shop", auth="oauth")
private = MCP("Little Shop · Private", auth="drf")

for server in (mcp, private):
    server.tool(stock, read_only=True)


@private.tool(read_only=True)
@mcp.tool(read_only=True)
def my_store(ctx: MCPContext) -> dict:
    """Return the store of the connected account."""
    return {"store": ctx.user.store.name}
