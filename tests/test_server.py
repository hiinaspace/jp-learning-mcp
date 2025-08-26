"""Tests for the Japanese Tutor MCP Server."""

import tempfile
from pathlib import Path

import pytest

from jp_learning_mcp.database import Database
from jp_learning_mcp.models import ConceptCreate, ReviewUpdate


class TestDatabase:
    """Test database operations."""

    @pytest.fixture
    def temp_db(self):
        """Create a temporary database for testing."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name

        db = Database(db_path)
        yield db

        # Cleanup
        Path(db_path).unlink(missing_ok=True)

    def test_create_and_get_concept(self, temp_db):
        """Test creating and retrieving a concept."""
        # Create a concept
        concept = temp_db.create_concept("て-form", "Using て-form for requests and connections")

        assert concept.name == "て-form"
        assert concept.description == "Using て-form for requests and connections"
        assert concept.stability == 1.0  # Default stability

        # Retrieve it
        retrieved = temp_db.get_concept_by_name("て-form")
        assert retrieved is not None
        assert retrieved.name == "て-form"
        assert retrieved.description == concept.description

    def test_add_review_and_calculate_retrievability(self, temp_db):
        """Test adding reviews and calculating retrievability."""
        # Create a concept
        temp_db.create_concept("particles-は", "Topic marker particle は")

        # Add a review
        temp_db.add_review("particles-は", "good")

        # Get the concept and check review history
        concept = temp_db.get_concept_by_name("particles-は")
        assert concept is not None

        review_history = temp_db.get_review_history("particles-は")
        assert len(review_history) == 1
        assert review_history[0].difficulty == "good"

        # Stability should have increased for "good" review
        assert concept.stability > 1.0

        # Fresh review should have high retrievability
        retrievability = concept.calculate_retrievability(review_history)
        assert retrievability > 0.9

    def test_stability_updates(self, temp_db):
        """Test that stability updates correctly based on difficulty."""
        temp_db.create_concept("test-concept", "Test concept")

        initial_concept = temp_db.get_concept_by_name("test-concept")
        initial_stability = initial_concept.stability

        # Test different difficulty ratings
        test_cases = [
            ("again", lambda s: s < initial_stability),  # Should decrease
            ("hard", lambda s: s < initial_stability),  # Should decrease
            ("good", lambda s: s > initial_stability),  # Should increase
            ("easy", lambda s: s > initial_stability),  # Should increase
        ]

        for difficulty, check in test_cases:
            # Reset concept
            temp_db.delete_concept("test-concept")
            temp_db.create_concept("test-concept", "Test concept")

            temp_db.add_review("test-concept", difficulty)
            concept = temp_db.get_concept_by_name("test-concept")

            assert check(concept.stability), f"Stability check failed for difficulty: {difficulty}"

    def test_note_operations(self, temp_db):
        """Test note CRUD operations."""
        # Create note
        note = temp_db.create_note("Student confuses は and が particles")
        assert note.id is not None
        assert note.note_text == "Student confuses は and が particles"

        # Update note
        updated = temp_db.update_note(note.id, "Student now understands は vs が distinction")
        assert updated is not None
        assert updated.note_text == "Student now understands は vs が distinction"
        assert updated.modified_at > updated.created_at

        # Get all notes
        notes = temp_db.get_all_notes()
        assert len(notes) == 1
        assert notes[0].id == note.id

        # Delete note
        success = temp_db.delete_note(note.id)
        assert success

        # Verify deletion
        notes = temp_db.get_all_notes()
        assert len(notes) == 0

    def test_rename_concept(self, temp_db):
        """Test renaming a concept."""
        # Create concept
        temp_db.create_concept("old-name", "Test concept")
        temp_db.add_review("old-name", "good")

        # Rename
        success = temp_db.rename_concept("old-name", "new-name")
        assert success

        # Verify old name is gone
        old_concept = temp_db.get_concept_by_name("old-name")
        assert old_concept is None

        # Verify new name exists with same data
        new_concept = temp_db.get_concept_by_name("new-name")
        assert new_concept is not None
        assert new_concept.description == "Test concept"

        review_history = temp_db.get_review_history("new-name")
        assert len(review_history) == 1
        assert review_history[0].concept_name == "new-name"


class TestIntegration:
    """Integration tests using the server tools."""

    @pytest.fixture
    def temp_server_db(self):
        """Set up server with temporary database."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name

        # Import after creating temp file to avoid issues
        from jp_learning_mcp import server

        # Replace the global database with our test database
        original_db = server.db
        server.db = Database(db_path)

        yield server

        # Restore original db
        server.db = original_db

        # Cleanup
        Path(db_path).unlink(missing_ok=True)

    def test_get_current_state_empty(self, temp_server_db):
        """Test getting current state from empty database."""
        server = temp_server_db

        # Access the actual function from the tool
        state = server.get_current_state.fn()
        assert len(state.concepts) == 0
        assert len(state.notes) == 0

    def test_add_concepts_and_get_state(self, temp_server_db):
        """Test adding concepts and retrieving state."""
        server = temp_server_db

        # Add some concepts
        concepts = [
            ConceptCreate(name="て-form", description="て-form usage"),
            ConceptCreate(name="particles", description="Basic particles は, が, を"),
        ]

        result = server.add_concepts.fn(concepts)
        assert "Created 2 new concept(s)" in result

        # Get current state
        state = server.get_current_state.fn()
        assert len(state.concepts) == 2

        # Check concept details
        concept_names = {c.name for c in state.concepts}
        assert "て-form" in concept_names
        assert "particles" in concept_names

        # New concepts should have low retrievability
        for concept in state.concepts:
            assert concept.retrievability < 0.5
            assert concept.last_reviewed_ago == "never reviewed"

    def test_batch_update_reviews(self, temp_server_db):
        """Test batch updating reviews."""
        server = temp_server_db

        # Add concepts first
        concepts = [ConceptCreate(name="test-1", description="Test concept 1")]
        server.add_concepts.fn(concepts)

        # Update reviews
        reviews = [ReviewUpdate(concept_name="test-1", difficulty="good")]
        result = server.batch_update_reviews.fn(reviews)
        assert "Updated 1 concept review(s)" in result

        # Check state after review
        state = server.get_current_state.fn()
        assert len(state.concepts) == 1
        concept = state.concepts[0]
        assert concept.retrievability > 0.9  # Fresh review should be high
        assert concept.last_reviewed_ago in ["just now", "1 minute ago"]  # Recent review

    def test_note_operations(self, temp_server_db):
        """Test note operations through server interface."""
        server = temp_server_db

        # Add note
        result = server.add_note.fn("Student struggles with conditionals")
        assert "Added note #" in result

        # Check state
        state = server.get_current_state.fn()
        assert len(state.notes) == 1
        note = state.notes[0]
        assert "conditionals" in note.note_text
        assert note.created_ago in ["just now", "1 minute ago"]  # Recent creation

        # Update note
        note_id = note.id
        result = server.update_note.fn(note_id, "Student improving with conditionals")
        assert f"Updated note #{note_id}" in result

        # Delete note
        result = server.delete_note.fn(note_id)
        assert f"Deleted note #{note_id}" in result

        # Verify deletion
        state = server.get_current_state.fn()
        assert len(state.notes) == 0
