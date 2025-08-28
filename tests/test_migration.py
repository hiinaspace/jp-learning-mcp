"""Tests for database migration logic."""

import tempfile
from pathlib import Path

import pytest

from jp_learning_mcp.database import Database
from jp_learning_mcp.models import ConceptStateEnum


class TestConceptStateMigration:
    """Test that existing concepts get migrated to appropriate states."""

    @pytest.fixture
    def temp_db_path(self):
        """Create a temporary database file path."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name

        yield db_path

        # Cleanup
        Path(db_path).unlink(missing_ok=True)

    def test_new_concepts_stay_new(self, temp_db_path):
        """New concepts without review history should stay in NEW state."""
        # Create database and add a concept
        db = Database(temp_db_path)
        concept = db.create_concept("new-concept", "A brand new concept")

        # Verify it starts in NEW state
        assert concept.concept_state == ConceptStateEnum.NEW

        # Create a new database instance (simulates app restart)
        db2 = Database(temp_db_path)

        # Verify concept is still NEW after migration
        migrated_concept = db2.get_concept_by_name("new-concept")
        assert migrated_concept is not None
        assert migrated_concept.concept_state == ConceptStateEnum.NEW

    def test_concepts_with_reviews_transition_to_learning(self, temp_db_path):
        """Concepts with review history should transition to LEARNING state initially."""
        # Create database and add a concept with reviews
        db = Database(temp_db_path)
        db.create_concept("practiced-concept", "A concept that was practiced")

        # Add some reviews (only 2 successful reviews)
        db.add_review("practiced-concept", "good")
        db.add_review("practiced-concept", "easy")

        # Create a new database instance (simulates app restart with migration)
        db2 = Database(temp_db_path)

        # Verify concept is in LEARNING state (needs 3 successful reviews to graduate)
        migrated_concept = db2.get_concept_by_name("practiced-concept")
        assert migrated_concept is not None
        assert migrated_concept.concept_state == ConceptStateEnum.LEARNING
        assert migrated_concept.learning_step == 1  # Two successful reviews → step 1

    def test_migration_is_idempotent(self, temp_db_path):
        """Running migration multiple times should be safe."""
        # Create database with mixed concept states
        db = Database(temp_db_path)

        # Create concepts
        db.create_concept("new-concept", "Never practiced")
        db.create_concept("practiced-concept", "Has reviews")

        # Add reviews to one concept (only 1 successful review)
        db.add_review("practiced-concept", "good")

        # Create multiple database instances (multiple migrations)
        Database(temp_db_path)  # db2 - unused but triggers migration
        db3 = Database(temp_db_path)

        # Verify final states are correct
        new_final = db3.get_concept_by_name("new-concept")
        practiced_final = db3.get_concept_by_name("practiced-concept")

        assert new_final is not None
        assert practiced_final is not None
        assert new_final.concept_state == ConceptStateEnum.NEW
        assert practiced_final.concept_state == ConceptStateEnum.LEARNING  # Only 1 successful review

    def test_mixed_migration_scenario(self, temp_db_path):
        """Test migration with a mix of new and practiced concepts."""
        # Create first database instance
        db = Database(temp_db_path)

        # Create multiple concepts
        concepts_data = [
            ("never-seen", "Never practiced", False),
            ("practiced-once", "Practiced once", True),
            ("practiced-lots", "Practiced many times", True),
            ("also-new", "Also never practiced", False),
        ]

        for name, desc, should_have_reviews in concepts_data:
            db.create_concept(name, desc)
            if should_have_reviews:
                # Add some review history
                db.add_review(name, "good")
                if name == "practiced-lots":
                    db.add_review(name, "easy")
                    db.add_review(name, "good")

        # Create new database instance to trigger migration
        db2 = Database(temp_db_path)

        # Verify migration results
        for name, _desc, should_have_reviews in concepts_data:
            concept = db2.get_concept_by_name(name)
            assert concept is not None

            if should_have_reviews:
                if name == "practiced-lots":
                    # 3 successful reviews → graduated to REVIEW
                    assert concept.concept_state == ConceptStateEnum.REVIEW, f"{name} should be REVIEW"
                else:
                    # 1 successful review → still in LEARNING
                    assert concept.concept_state == ConceptStateEnum.LEARNING, f"{name} should be LEARNING"
            else:
                assert concept.concept_state == ConceptStateEnum.NEW, f"{name} should be NEW"
