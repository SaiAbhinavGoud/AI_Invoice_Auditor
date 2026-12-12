"""FastMCP server exposing the 6 Invoice Processing Tools."""
from mcp.server.fastmcp import FastMCP
from src.mcp_servers.invoice_tools import (
    business_validation_tool,
    data_completeness_checker_tool,
    data_harvester_tool,
    insight_reporter_tool,
    invoice_watcher_tool,
    lang_bridge_tool,
)

mcp = FastMCP("invoice-auditor-tools")

mcp.tool()(invoice_watcher_tool)
mcp.tool()(data_harvester_tool)
mcp.tool()(lang_bridge_tool)
mcp.tool()(data_completeness_checker_tool)
mcp.tool()(business_validation_tool)
mcp.tool()(insight_reporter_tool)


if __name__ == "__main__":
    mcp.run()
