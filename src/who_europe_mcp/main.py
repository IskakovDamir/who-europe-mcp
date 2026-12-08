import sys

import click

from .tools import *  # noqa: F403 import all tools to register them


@click.command(name="run")
@click.option(
    "-t",
    "--transport",
    "transport",
    type=click.Choice(["stdio", "streamable-http"]),
    default="stdio",
    envvar="MCP_TRANSPORT",
    help="MCP transport. Defaults to 'stdio'.",
)
@click.option("-p", "--port", "port", type=int, default=8000, envvar="MCP_PORT", help="Port for streamable HTTP.")
@click.option(
    "-h", "--host", "hostname", type=str, default="127.0.0.1", envvar="MCP_HOSTNAME", help="Host for streamable HTTP."
)
@click.option("-v", "--version", "version", is_flag=True, help="Print the package version and exit.")
def run_app(transport: str = "stdio", port: int = 8000, hostname: str = "127.0.0.1", version: bool = False) -> None:
    """Run the MCP server "who-europe-mcp" over stdio (default) or streamable HTTP."""
    if version:
        from who_europe_mcp import __version__

        click.echo(__version__)
        sys.exit(0)

    from who_europe_mcp.mcp import mcp

    if transport == "streamable-http":
        mcp.run(transport="streamable-http", host=hostname, port=port)
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    run_app()
