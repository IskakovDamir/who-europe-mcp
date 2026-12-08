from fastmcp import FastMCP

mcp: FastMCP = FastMCP(
    name="who-europe-mcp",
    instructions="MCP server for the WHO/Europe Data Warehouse and the WHO Mortality Database, with a years-of-life-lost calculator",
    on_duplicate_tools="error",
)
