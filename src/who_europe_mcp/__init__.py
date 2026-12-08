from importlib.metadata import version

from who_europe_mcp.main import run_app
from who_europe_mcp.mcp import mcp

__version__ = version("who-europe-mcp")

__all__ = ["mcp", "run_app", "__version__"]
