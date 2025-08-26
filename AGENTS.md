# Japanese Tutor MCP Server - Implementation Notes

This document captures key implementation details and decisions for the Japanese tutor MCP server experiment. It serves as persistent context to survive conversation compaction.

## Project Overview

An MCP server that provides persistent memory for AI Japanese language tutoring, bridging the gap between AI's natural language teaching abilities and SRS (Spaced Repetition System) memory models.

## Architecture Decisions

### Tech Stack
- **FastMCP**: Python MCP server framework with minimal boilerplate
- **SQLModel**: Combines Pydantic models + SQLAlchemy for clean API schemas
- **SQLite**: Simple, portable database for single-user experiment
- **thefuzz**: Fuzzy string matching for concept name variations
- **uv/pyproject.toml**: Dependency management

### Data Model Design
- **Concepts**: Teachable units (e.g., "て-form-requests", "post-office-vocabulary")
- **ReviewHistory**: Separate table for review events with Anki-style difficulty ratings
- **Notes**: Freeform teacher observations that persist between sessions

### Key Design Principles
1. **Transparency**: AI can discuss tool calls and internal state openly since user is also developer
2. **Natural Integration**: Tools designed for AI ease-of-use, not raw JSON exposure
3. **Pedagogical Focus**: AI handles teaching, MCP handles persistent memory
4. **Single User MVP**: No multi-user complexity, maximum transparency

## Tool API Summary

### Core Tools
- `get_current_state()` → Complete state with human-readable timestamps
- `batch_update_reviews(reviews)` → Update review history, recalculate retrievability
- `add_concepts(concepts)` → Create new teachable concepts
- `add_note(text)`, `update_note(id, text)`, `delete_note(id)` → Note management

### Advanced Tools
- `split_concept(old_name, new_concepts)` → Split concept, distribute history
- `merge_concepts(old_names, new_concept, strategy)` → Combine concepts
- `rename_concept(old_name, new_name)` → Update concept name

## Retrievability Algorithm

Simple exponential decay model:
```
retrievability = stability × exp(-time_since_review / decay_constant)
```

- Stability increases with successful reviews (easy/good), decreases with failures (again/hard)
- All date mathematics handled server-side
- AI receives human-readable relative times ("3 days ago", "2 hours ago")

## Session Flow Pattern

1. **Initialization**: `get_current_state()` → AI loads complete context
2. **Learning**: Natural conversation, AI tracks concepts demonstrated
3. **Review**: AI assesses performance, calls `batch_update_reviews()`
4. **Maintenance**: Optional concept splitting/merging, note updates

## Error Handling Strategy

- **Tool-level validation**: Return descriptive errors for AI to retry
- **Duplicate concepts**: Error with suggestion to use different name
- **Invalid difficulty ratings**: Error listing valid options
- **Database failures**: Fail fast with clear error messages

## Testing Approach

- Unit tests for models and retrievability calculations
- Integration tests with in-memory SQLite databases
- Tool execution tests for MCP integration
- Test fixtures with realistic Japanese learning scenarios

## Implementation Notes

### Fuzzy Concept Matching
- Use thefuzz for handling minor variations in concept names
- Threshold tuning based on real usage patterns

### Database Schema
- SQLModel handles schema generation automatically
- No complex normalization needed for single-user experiment
- Foreign keys for data integrity but minimal indexing

### FastMCP Integration
- Leverage Pydantic schemas for clean tool definitions
- Use @mcp.tool decorators for automatic tool registration
- Handle database connections in tool context

## Success Metrics

The system succeeds if it enables natural tutoring sessions with pedagogical continuity across conversations, where:
- Concepts follow appropriate spaced repetition schedules
- AI successfully uses notes to remember student-specific patterns
- Technical scaffolding remains unobtrusive despite transparency
- Learning feels like working with a private tutor who keeps detailed notes

## Future Considerations

While designed as single-user MVP, architecture avoids decisions that would prevent scaling:
- Concept-based structure could extend to other languages
- MCP protocol allows different clients
- Database schema could accommodate multiple users with minimal changes

The experiment focuses on proving MCP can bridge LLM context limitations for spaced repetition learning.
