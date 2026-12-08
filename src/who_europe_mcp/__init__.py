from importlib.metadata import version

from who_europe_mcp.main import run_app
from who_europe_mcp.mcp import mcp

__version__ = version("who_europe_mcp")

__all__ = [
    "mcp",
    "run_app",
    "__version__"
]


if __name__ == "__main__":
    run_app()
