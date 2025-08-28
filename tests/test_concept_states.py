"""Tests demonstrating the concept state ambiguity problem and FSRS-inspired solutions."""

import tempfile
from pathlib import Path

import pytest
from fastmcp import Client
from freezegun import freeze_time

from jp_learning_mcp.database import Database
from jp_learning_mcp.server import mcp


class TestConceptStateAmbiguity:
    """Tests that demonstrate the current ambiguity problem between new and poorly-performing concepts."""

    @pytest.fixture
    def temp_db_server(self):
        """Create a temporary database and configure the server to use it."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name

        # Create database instance with temp path
        temp_db = Database(db_path)

        # Replace the global db instance in server module
        import jp_learning_mcp.server as server_module

        original_db = server_module.db
        server_module.db = temp_db

        yield mcp

        # Cleanup
        server_module.db = original_db
        Path(db_path).unlink(missing_ok=True)

    @freeze_time("2024-01-01 12:00:00")
    async def test_new_vs_forgotten_concept_ambiguity(self, temp_db_server):
        """
        FAILING TEST: Demonstrates that new concepts and poorly-performing concepts
        both show low retrievability (~0.1), making them indistinguishable.

        This is the core problem we need to solve with FSRS-inspired states.
        """
        async with Client(temp_db_server) as client:
            # Create two concepts
            await client.call_tool(
                "add_concepts",
                {
                    "concepts": [
                        {"name": "new-concept", "description": "A concept that has never been practiced"},
                        {
                            "name": "struggling-concept",
                            "description": "A concept that was practiced but performed poorly",
                        },
                    ]
                },
            )

            # Practice the "struggling" concept with poor performance multiple times
            await client.call_tool(
                "batch_update_reviews", {"reviews": [{"concept_name": "struggling-concept", "difficulty": "again"}]}
            )

            # Advance time so the struggling concept's retrievability decays
            with freeze_time("2024-01-15 12:00:00"):  # 14 days later
                await client.call_tool(
                    "batch_update_reviews", {"reviews": [{"concept_name": "struggling-concept", "difficulty": "again"}]}
                )

            # Get current state - this should show the ambiguity
            with freeze_time("2024-01-30 12:00:00"):  # 29 days from start
                result = await client.call_tool("get_current_state", {})
                current_state = result.data
                concepts = {c.name: c for c in current_state.concepts}

                new_concept = concepts["new-concept"]
                struggling_concept = concepts["struggling-concept"]

                # PROBLEM: Both concepts have similar low retrievability
                # An AI tutor cannot distinguish between:
                # - A concept that needs introduction (new-concept)
                # - A concept that needs review/remediation (struggling-concept)

                # Let's see the actual values to understand the problem better
                print(
                    f"\nDEBUG - New concept: {new_concept.name}, state: {new_concept.concept_state}, status_hint: {new_concept.status_hint}, retrievability: {new_concept.retrievability}, last_reviewed: {new_concept.last_reviewed_ago}"
                )
                print(
                    f"DEBUG - Struggling concept: {struggling_concept.name}, state: {struggling_concept.concept_state}, status_hint: {struggling_concept.status_hint}, retrievability: {struggling_concept.retrievability}, last_reviewed: {struggling_concept.last_reviewed_ago}"
                )

                # The REAL problem is that even if retrievability is different,
                # both concepts might have low values that don't tell the AI tutor
                # HOW to treat them differently

                # SOLUTION: Now we have state information and status hints!
                # The AI tutor can clearly distinguish between these concepts:

                # New concept should be clearly marked for introduction
                assert new_concept.concept_state == "new", f"Expected NEW state, got {new_concept.concept_state}"
                assert new_concept.status_hint == "needs_introduction", (
                    f"Expected needs_introduction hint, got {new_concept.status_hint}"
                )

                # Struggling concept should be clearly marked as needing review/remediation
                assert struggling_concept.concept_state == "review", (
                    f"Expected REVIEW state, got {struggling_concept.concept_state}"
                )
                assert struggling_concept.status_hint == "forgotten", (
                    f"Expected forgotten hint, got {struggling_concept.status_hint}"
                )

                # The AI tutor now has clear, distinct guidance:
                # - new_concept: "needs_introduction"
                # - struggling_concept: "forgotten" (needs review/remediation)
                # This solves the core ambiguity problem!

    async def test_ai_tutor_cannot_prioritize_concepts(self, temp_db_server):
        """
        FAILING TEST: Demonstrates that the current system provides insufficient information
        for an AI tutor to prioritize concepts appropriately.
        """
        async with Client(temp_db_server) as client:
            # Create a variety of concepts with different histories
            await client.call_tool(
                "add_concepts",
                {
                    "concepts": [
                        {"name": "never-seen", "description": "Never been introduced"},
                        {"name": "learned-well", "description": "Mastered concept"},
                        {"name": "needs-help", "description": "Struggling concept"},
                        {"name": "rusty", "description": "Previously known but forgotten"},
                    ]
                },
            )

            # Simulate different learning histories
            with freeze_time("2024-01-01"):
                # Learn one concept well
                await client.call_tool(
                    "batch_update_reviews", {"reviews": [{"concept_name": "learned-well", "difficulty": "good"}]}
                )

            with freeze_time("2024-01-03"):
                await client.call_tool(
                    "batch_update_reviews", {"reviews": [{"concept_name": "learned-well", "difficulty": "easy"}]}
                )

                # Struggle with another
                await client.call_tool(
                    "batch_update_reviews", {"reviews": [{"concept_name": "needs-help", "difficulty": "again"}]}
                )

            with freeze_time("2024-01-05"):
                await client.call_tool(
                    "batch_update_reviews", {"reviews": [{"concept_name": "needs-help", "difficulty": "hard"}]}
                )

                # Learn the rusty concept well, then let it decay
                await client.call_tool(
                    "batch_update_reviews", {"reviews": [{"concept_name": "rusty", "difficulty": "good"}]}
                )

            with freeze_time("2024-01-07"):
                await client.call_tool(
                    "batch_update_reviews", {"reviews": [{"concept_name": "rusty", "difficulty": "easy"}]}
                )

            # Check state after significant time has passed
            with freeze_time("2024-02-01"):  # ~3 weeks later
                result = await client.call_tool("get_current_state", {})
                current_state = result.data
                concepts = {c.name: c for c in current_state.concepts}

                # The AI tutor needs to be able to distinguish between these scenarios:
                # We verify all expected concepts exist
                expected_concepts = ["never-seen", "learned-well", "needs-help", "rusty"]
                for concept_name in expected_concepts:
                    assert concept_name in concepts, f"Expected concept '{concept_name}' not found"

                # PROBLEM: Current system doesn't provide enough context
                # All we get is retrievability + "last_reviewed_ago"
                # This is insufficient for pedagogical decisions

                # What the AI tutor actually needs:
                # - "never-seen": status_hint = "needs_introduction"
                # - "learned-well": status_hint = "stable" or "review_later"
                # - "needs-help": status_hint = "needs_remediation"
                # - "rusty": status_hint = "needs_review" (different from introduction!)

                # This will FAIL until we add state information
                for concept_name, concept in concepts.items():
                    assert hasattr(concept, "status_hint"), (
                        f"Concept '{concept_name}' lacks status_hint for AI tutor guidance. Current data: {concept}"
                    )
                    assert hasattr(concept, "concept_state"), (
                        f"Concept '{concept_name}' lacks concept_state information. "
                        f"AI cannot distinguish learning phase."
                    )

    @freeze_time("2024-01-01")
    async def test_learning_progression_not_supported(self, temp_db_server):
        """
        FAILING TEST: Current system doesn't support proper learning progression.
        New concepts should follow fixed intervals (1d, 3d, 7d) not exponential decay.
        """
        async with Client(temp_db_server) as client:
            # Add a new concept
            await client.call_tool(
                "add_concepts", {"concepts": [{"name": "learning-concept", "description": "Concept in learning phase"}]}
            )

            # First review - should move to learning state with first interval (1 day)
            await client.call_tool(
                "batch_update_reviews", {"reviews": [{"concept_name": "learning-concept", "difficulty": "good"}]}
            )

            result = await client.call_tool("get_current_state", {})
            current_state = result.data
            concepts = {c.name: c for c in current_state.concepts}
            learning_concept = concepts["learning-concept"]

            # This will FAIL - we need learning state tracking
            assert hasattr(learning_concept, "learning_step"), (
                "Learning concepts should track their step in the learning progression"
            )
            assert hasattr(learning_concept, "next_review_due"), (
                "Learning concepts should show when they're due for next review"
            )

            # Advance time by 1 day - concept should be due for review
            with freeze_time("2024-01-02"):
                result = await client.call_tool("get_current_state", {})
                current_state = result.data
                concepts = {c.name: c for c in current_state.concepts}
                learning_concept = concepts["learning-concept"]

                # Should be due for next learning step
                assert (
                    hasattr(learning_concept, "status_hint") and learning_concept.status_hint == "due_for_learning_step"
                ), (
                    f"After 1 day, learning concept should be due for next step. "
                    f"Got status_hint: {getattr(learning_concept, 'status_hint', 'missing')}"
                )
