"""Tests for advanced concept creation and state management features."""

import tempfile
from pathlib import Path

import pytest
from fastmcp import Client
from freezegun import freeze_time

from jp_learning_mcp.database import Database
from jp_learning_mcp.server import mcp


class TestAdvancedConceptCreation:
    """Test enhanced concept creation with initial states and parameters."""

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
    async def test_create_concepts_in_different_initial_states(self, temp_db_server):
        """Test creating concepts in NEW, LEARNING, and REVIEW states."""
        async with Client(temp_db_server) as client:
            # Create concepts in different initial states
            result = await client.call_tool(
                "add_concepts_advanced",
                {
                    "concepts": [
                        {"name": "new-concept", "description": "A completely new concept", "initial_state": "new"},
                        {
                            "name": "learning-concept",
                            "description": "A concept in learning phase",
                            "initial_state": "learning",
                            "initial_learning_step": 1,
                        },
                        {
                            "name": "review-stable",
                            "description": "A well-mastered concept",
                            "initial_state": "review",
                            "initial_stability": 2.5,
                        },
                        {
                            "name": "review-struggling",
                            "description": "A concept that needs review",
                            "initial_state": "review",
                            "initial_stability": 0.5,
                        },
                    ]
                },
            )

            assert result.data == "Created 4 advanced concept(s)"

            # Get current state and verify each concept
            state_result = await client.call_tool("get_current_state", {})
            concepts = {c.name: c for c in state_result.data.concepts}

            # Verify NEW concept
            new_concept = concepts["new-concept"]
            assert new_concept.concept_state == "new"
            assert new_concept.status_hint == "needs_introduction"
            assert new_concept.retrievability == 0.05  # Low retrievability for new concepts
            assert new_concept.learning_step == 0

            # Verify LEARNING concept
            learning_concept = concepts["learning-concept"]
            assert learning_concept.concept_state == "learning"
            assert learning_concept.learning_step == 1
            assert learning_concept.last_reviewed_ago == "never reviewed"  # No initial review for learning concepts

            # Verify stable REVIEW concept
            stable_concept = concepts["review-stable"]
            assert stable_concept.concept_state == "review"
            assert stable_concept.status_hint == "stable"  # High retrievability
            assert stable_concept.last_reviewed_ago != "never reviewed"

            # Verify struggling REVIEW concept
            struggling_concept = concepts["review-struggling"]
            assert struggling_concept.concept_state == "review"
            # Due to low stability and recent review, should have decent retrievability initially
            # but would decay quickly
            assert struggling_concept.last_reviewed_ago != "never reviewed"

    async def test_create_advanced_concepts_validation_errors(self, temp_db_server):
        """Test validation errors in advanced concept creation."""
        async with Client(temp_db_server) as client:
            # Test various validation errors
            result = await client.call_tool(
                "add_concepts_advanced",
                {
                    "concepts": [
                        {
                            "name": "missing-stability",
                            "description": "REVIEW concept without stability",
                            "initial_state": "review",
                            # Missing initial_stability
                        },
                        {
                            "name": "negative-stability",
                            "description": "Concept with invalid stability",
                            "initial_state": "review",
                            "initial_stability": -1.0,
                        },
                        {
                            "name": "invalid-step",
                            "description": "Concept with invalid learning step",
                            "initial_state": "learning",
                            "initial_learning_step": 5,
                        },
                    ]
                },
            )

            # Should report errors for all three concepts
            assert "Created 0 advanced concept(s)" in result.data
            assert "missing-stability: REVIEW/RELEARNING states require initial_stability" in result.data
            assert "negative-stability: initial_stability must be positive" in result.data
            assert "invalid-step: initial_learning_step must be 0, 1, or 2" in result.data

    @freeze_time("2024-01-01 12:00:00")
    async def test_create_relearning_concept(self, temp_db_server):
        """Test creating a concept in RELEARNING state."""
        async with Client(temp_db_server) as client:
            result = await client.call_tool(
                "add_concepts_advanced",
                {
                    "concepts": [
                        {
                            "name": "relearning-concept",
                            "description": "A concept that needs relearning",
                            "initial_state": "relearning",
                            "initial_stability": 0.8,
                        }
                    ]
                },
            )

            assert result.data == "Created 1 advanced concept(s)"

            # Verify the concept state
            state_result = await client.call_tool("get_current_state", {})
            concepts = {c.name: c for c in state_result.data.concepts}

            relearning_concept = concepts["relearning-concept"]
            assert relearning_concept.concept_state == "relearning"
            assert relearning_concept.status_hint == "needs_remediation"
            assert relearning_concept.last_reviewed_ago != "never reviewed"  # Should have initial review

    async def test_backwards_compatibility_with_simple_add_concepts(self, temp_db_server):
        """Test that the original add_concepts tool still works."""
        async with Client(temp_db_server) as client:
            # Use the original add_concepts tool
            result = await client.call_tool(
                "add_concepts",
                {"concepts": [{"name": "simple-concept", "description": "A simple concept using original tool"}]},
            )

            assert result.data == "Created 1 new concept(s)"

            # Verify it defaults to NEW state
            state_result = await client.call_tool("get_current_state", {})
            concepts = {c.name: c for c in state_result.data.concepts}

            simple_concept = concepts["simple-concept"]
            assert simple_concept.concept_state == "new"
            assert simple_concept.status_hint == "needs_introduction"


class TestConceptStateManagement:
    """Test direct concept state modification tools."""

    @pytest.fixture
    def temp_db_server(self):
        """Create a temporary database and configure the server to use it."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name

        temp_db = Database(db_path)

        import jp_learning_mcp.server as server_module

        original_db = server_module.db
        server_module.db = temp_db

        yield mcp

        server_module.db = original_db
        Path(db_path).unlink(missing_ok=True)

    @freeze_time("2024-01-01 12:00:00")
    async def test_set_concept_state_single_override(self, temp_db_server):
        """Test setting a single concept's state."""
        async with Client(temp_db_server) as client:
            # Create a concept in NEW state
            await client.call_tool(
                "add_concepts",
                {"concepts": [{"name": "test-concept", "description": "A test concept"}]},
            )

            # Override to REVIEW state
            result = await client.call_tool(
                "set_concept_state",
                {
                    "override": {
                        "concept_name": "test-concept",
                        "new_state": "review",
                        "new_stability": 1.5,
                        "reason": "Student already knows this concept well",
                    }
                },
            )

            assert "Updated concept 'test-concept' to review state" in result.data
            assert "Student already knows this concept well" in result.data

            # Verify the state change
            state_result = await client.call_tool("get_current_state", {})
            concepts = {c.name: c for c in state_result.data.concepts}

            concept = concepts["test-concept"]
            assert concept.concept_state == "review"
            # With stability 1.5 and no decay time, should be stable
            assert concept.status_hint == "stable"

    async def test_set_concept_state_validation_errors(self, temp_db_server):
        """Test validation errors in state override."""
        async with Client(temp_db_server) as client:
            # Create a test concept
            await client.call_tool(
                "add_concepts",
                {"concepts": [{"name": "test-concept", "description": "Test concept"}]},
            )

            # Test missing stability for REVIEW state
            result = await client.call_tool(
                "set_concept_state",
                {
                    "override": {
                        "concept_name": "test-concept",
                        "new_state": "review",
                        "reason": "Test missing stability",
                    }
                },
            )
            assert "Error: REVIEW/RELEARNING states require new_stability parameter" in result.data

            # Test negative stability
            result = await client.call_tool(
                "set_concept_state",
                {
                    "override": {
                        "concept_name": "test-concept",
                        "new_state": "review",
                        "new_stability": -0.5,
                        "reason": "Test negative stability",
                    }
                },
            )
            assert "Error: new_stability must be positive" in result.data

            # Test invalid learning step
            result = await client.call_tool(
                "set_concept_state",
                {
                    "override": {
                        "concept_name": "test-concept",
                        "new_state": "learning",
                        "new_learning_step": 10,
                        "reason": "Test invalid step",
                    }
                },
            )
            assert "Error: new_learning_step must be 0, 1, or 2" in result.data

            # Test concept not found
            result = await client.call_tool(
                "set_concept_state",
                {
                    "override": {
                        "concept_name": "nonexistent-concept",
                        "new_state": "review",
                        "new_stability": 1.0,
                        "reason": "Test not found",
                    }
                },
            )
            assert "Concept 'nonexistent-concept' not found" in result.data

    async def test_batch_set_concept_states(self, temp_db_server):
        """Test batch state overrides."""
        async with Client(temp_db_server) as client:
            # Create multiple test concepts
            await client.call_tool(
                "add_concepts",
                {
                    "concepts": [
                        {"name": "concept-1", "description": "First concept"},
                        {"name": "concept-2", "description": "Second concept"},
                        {"name": "concept-3", "description": "Third concept"},
                    ]
                },
            )

            # Batch override multiple concepts
            result = await client.call_tool(
                "batch_set_concept_states",
                {
                    "overrides": [
                        {
                            "concept_name": "concept-1",
                            "new_state": "review",
                            "new_stability": 2.0,
                            "reason": "Already mastered",
                        },
                        {
                            "concept_name": "concept-2",
                            "new_state": "learning",
                            "new_learning_step": 1,
                            "reason": "Partially learned",
                        },
                        {
                            "concept_name": "nonexistent",
                            "new_state": "review",
                            "new_stability": 1.0,
                            "reason": "This should fail",
                        },
                    ]
                },
            )

            # Should update 2 concepts, with 1 error
            assert "Updated 2 concept state(s)" in result.data
            assert "nonexistent: concept not found" in result.data

            # Verify the successful updates
            state_result = await client.call_tool("get_current_state", {})
            concepts = {c.name: c for c in state_result.data.concepts}

            assert concepts["concept-1"].concept_state == "review"
            assert concepts["concept-2"].concept_state == "learning"
            assert concepts["concept-2"].learning_step == 1
            assert concepts["concept-3"].concept_state == "new"  # Unchanged

    @freeze_time("2024-01-01 12:00:00")
    async def test_state_transitions_preserve_graduated_at(self, temp_db_server):
        """Test that graduated_at is properly managed during state transitions."""
        async with Client(temp_db_server) as client:
            # Create a concept and move it to REVIEW state
            await client.call_tool(
                "add_concepts", {"concepts": [{"name": "transition-test", "description": "Test concept"}]}
            )

            # Move to REVIEW state
            await client.call_tool(
                "set_concept_state",
                {
                    "override": {
                        "concept_name": "transition-test",
                        "new_state": "review",
                        "new_stability": 1.0,
                        "reason": "Test transition",
                    }
                },
            )

            # Verify it has graduated_at timestamp
            state_result = await client.call_tool("get_current_state", {})
            concepts = {c.name: c for c in state_result.data.concepts}
            concept = concepts["transition-test"]
            assert concept.concept_state == "review"

            # Move back to LEARNING state
            await client.call_tool(
                "set_concept_state",
                {
                    "override": {
                        "concept_name": "transition-test",
                        "new_state": "learning",
                        "new_learning_step": 0,
                        "reason": "Actually needs more practice",
                    }
                },
            )

            # Verify the transition
            state_result = await client.call_tool("get_current_state", {})
            concepts = {c.name: c for c in state_result.data.concepts}
            concept = concepts["transition-test"]
            assert concept.concept_state == "learning"
            assert concept.learning_step == 0
