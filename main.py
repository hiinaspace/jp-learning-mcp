#!/usr/bin/env python3
"""Main entry point for the Japanese Tutor MCP Server."""

from jp_learning_mcp import mcp

if __name__ == "__main__":
    print("🇯🇵 Starting Japanese Tutor MCP Server...")
    print("Available tools:")
    print("  - get_current_state: Load all concepts and notes")
    print("  - add_concepts: Create new learnable concepts")
    print("  - batch_update_reviews: Update review performance")
    print("  - add_note, update_note, delete_note: Manage teacher notes")
    print("  - split_concept, merge_concepts: Reorganize concepts")
    print("  - rename_concept: Rename existing concepts")
    print()
    print("Connect with Claude Desktop or another MCP client to start learning!")
    print("=" * 60)
    mcp.run()
