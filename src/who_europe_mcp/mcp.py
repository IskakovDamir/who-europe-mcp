from importlib.metadata import version

from mcp.server import MCPServer

INSTRUCTIONS = (
    "Tools for the WHO Regional Office for Europe Data Warehouse (European Health for All database, "
    "European mortality database and the other data sets it publishes) and for the WHO Mortality Database "
    "raw files, plus a years-of-life-lost calculator. Every result carries a `source` block with the data set, "
    "URL, the time the data were retrieved from WHO, data version, citation and WHO's caveats; quote it when you "
    "report numbers. When the files cannot answer a request exactly, a tool refuses and names the code or the "
    "years to ask for, so follow that hint and do not report the refused request as zero deaths."
)

mcp: MCPServer = MCPServer(
    name="who-europe-mcp",
    title="WHO/Europe and WHO Mortality Database",
    version=version("who-europe-mcp"),
    instructions=INSTRUCTIONS,
)
