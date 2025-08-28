#!/usr/bin/env python3
"""Main entry point for the Japanese Tutor MCP Server."""

from jp_learning_mcp import mcp

if __name__ == "__main__":
    # mcp.run(transport="http", host="127.0.0.1", port=28301)
    mcp.run()
