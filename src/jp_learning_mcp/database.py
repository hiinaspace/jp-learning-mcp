"""Database utilities and helper functions."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import platformdirs
from sqlalchemy import desc, text
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, SQLModel, create_engine, select

from .models import Concept, ConceptStateEnum, Note, ReviewHistory


def get_human_readable_time(dt: datetime) -> str:
    """Convert a datetime to human-readable relative time."""
    now = datetime.now(timezone.utc)

    # Ensure dt is timezone-aware
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    diff = now - dt

    total_seconds = diff.total_seconds()

    if total_seconds < 60:
        return "just now"
    elif total_seconds < 3600:  # Less than 1 hour
        minutes = int(total_seconds // 60)
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    elif total_seconds < 86400:  # Less than 1 day
        hours = int(total_seconds // 3600)
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    else:  # 1 day or more
        days = int(total_seconds // 86400)
        return f"{days} day{'s' if days != 1 else ''} ago"


def get_human_readable_future_time(dt: datetime) -> str:
    """Convert a future datetime to human-readable relative time."""
    now = datetime.now(timezone.utc)

    # Ensure dt is timezone-aware
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    diff = dt - now
    total_seconds = diff.total_seconds()

    if total_seconds < 0:
        return "now"  # Already due
    elif total_seconds < 60:
        return "now"
    elif total_seconds < 3600:  # Less than 1 hour
        minutes = int(total_seconds // 60)
        return f"in {minutes} minute{'s' if minutes != 1 else ''}"
    elif total_seconds < 24 * 3600:  # Less than 1 day
        hours = int(total_seconds // 3600)
        return f"in {hours} hour{'s' if hours != 1 else ''}"
    else:
        days = int(total_seconds // (24 * 3600))
        return f"in {days} day{'s' if days != 1 else ''}"


class Database:
    """Database connection and operations manager."""

    def __init__(self, database_path: str | None = None):
        """Initialize database connection."""
        if database_path is None:
            # Use platformdirs to get appropriate user data directory
            data_dir = Path(platformdirs.user_data_dir("jp-learning-mcp", "hiina"))
            data_dir.mkdir(parents=True, exist_ok=True)
            database_path = data_dir / "jp_tutor.db"

        self.database_path = Path(database_path)
        self.engine = create_engine(f"sqlite:///{self.database_path}")

        # Create all tables
        SQLModel.metadata.create_all(self.engine)

        # Run schema migration for new columns
        self._migrate_schema()

        # Run migration to set initial states for existing concepts
        self._migrate_concept_states()

    def get_session(self) -> Session:
        """Get a database session."""
        return Session(self.engine)

    def _migrate_schema(self) -> None:
        """Add new columns to existing tables if they don't exist."""
        with self.get_session() as session:
            try:
                # Check if the new columns exist by trying to select them
                session.exec(select(Concept.concept_state, Concept.learning_step, Concept.graduated_at).limit(1))
            except OperationalError:
                # Columns don't exist, add them with ALTER TABLE
                try:
                    # Add new columns without defaults first
                    session.execute(text("ALTER TABLE concept ADD COLUMN concept_state TEXT"))
                    session.execute(text("ALTER TABLE concept ADD COLUMN learning_step INTEGER"))
                    session.execute(text("ALTER TABLE concept ADD COLUMN graduated_at TIMESTAMP"))

                    # Now set default values for existing rows
                    session.execute(text("UPDATE concept SET concept_state = 'NEW' WHERE concept_state IS NULL"))
                    session.execute(text("UPDATE concept SET learning_step = 0 WHERE learning_step IS NULL"))

                    # Also fix any lowercase enum values from previous versions
                    session.execute(text("UPDATE concept SET concept_state = 'NEW' WHERE concept_state = 'new'"))
                    session.execute(
                        text("UPDATE concept SET concept_state = 'LEARNING' WHERE concept_state = 'learning'")
                    )
                    session.execute(text("UPDATE concept SET concept_state = 'REVIEW' WHERE concept_state = 'review'"))
                    session.execute(
                        text("UPDATE concept SET concept_state = 'RELEARNING' WHERE concept_state = 'relearning'")
                    )

                    session.commit()
                except OperationalError:
                    # Columns might already exist or other error, continue silently
                    session.rollback()

    def get_all_concepts(self) -> list[Concept]:
        """Get all concepts with their review history."""
        with self.get_session() as session:
            statement = select(Concept)
            concepts = session.exec(statement).all()
            return list(concepts)

    def get_concept_by_name(self, name: str) -> Concept | None:
        """Get a specific concept by name."""
        with self.get_session() as session:
            statement = select(Concept).where(Concept.name == name)
            concept = session.exec(statement).first()
            return concept

    def get_review_history(self, concept_name: str) -> list[ReviewHistory]:
        """Get review history for a concept."""
        with self.get_session() as session:
            statement = select(ReviewHistory).where(ReviewHistory.concept_name == concept_name)
            return list(session.exec(statement).all())

    def create_concept(
        self,
        name: str,
        description: str,
        initial_state: ConceptStateEnum | None = None,
        initial_stability: float | None = None,
        initial_learning_step: int | None = None,
    ) -> Concept:
        """Create a new concept with optional initial state parameters."""
        with self.get_session() as session:
            concept = Concept(name=name, description=description)

            # Set initial state if provided
            if initial_state is not None:
                concept.concept_state = initial_state

            # Set initial stability if provided
            if initial_stability is not None:
                concept.stability = initial_stability

            # Set initial learning step if provided
            if initial_learning_step is not None:
                concept.learning_step = initial_learning_step

            # For non-NEW states, set graduated_at if transitioning to REVIEW
            if initial_state == ConceptStateEnum.REVIEW:
                concept.graduated_at = datetime.now(timezone.utc)

            session.add(concept)
            session.commit()
            session.refresh(concept)
            return concept

    def add_review(self, concept_name: str, difficulty: str) -> None:
        """Add a review for a concept and update its stability."""
        with self.get_session() as session:
            # Get the concept
            concept = session.exec(select(Concept).where(Concept.name == concept_name)).first()

            if not concept:
                msg = f"Concept '{concept_name}' not found"
                raise ValueError(msg)

            # Handle state transitions
            if concept.concept_state == ConceptStateEnum.NEW:
                # First review moves from NEW to LEARNING state
                concept.concept_state = ConceptStateEnum.LEARNING
                concept.learning_step = 0  # Start at step 0, will be incremented below if successful

            # Handle LEARNING state logic (including newly transitioned concepts)
            if concept.concept_state == ConceptStateEnum.LEARNING:
                # Check how many reviews this concept has had
                existing_reviews = session.exec(
                    select(ReviewHistory).where(ReviewHistory.concept_name == concept_name)
                ).all()

                if difficulty in ["good", "easy"]:
                    # For LEARNING concepts, we advance to the next step only after
                    # sufficient successful reviews, not based on time
                    successful_reviews = [r for r in existing_reviews if r.difficulty in ["good", "easy"]]

                    # Count this review as successful (it will be added after this logic)
                    total_successful = len(successful_reviews) + 1

                    # Advance learning step based on total successful reviews
                    if total_successful >= 3:
                        # Graduate to REVIEW state after 3 successful reviews
                        concept.concept_state = ConceptStateEnum.REVIEW
                        concept.graduated_at = datetime.now(timezone.utc)
                    elif total_successful == 2:
                        concept.learning_step = 1  # Move to step 1 (3-day interval)
                    elif total_successful == 1:
                        concept.learning_step = 0  # Stay at step 0 (1-day interval)
                elif difficulty in ["again", "hard"]:
                    # After multiple attempts (including failures), move to REVIEW state
                    # The concept has been practiced enough to graduate, even with poor performance
                    if len(existing_reviews) >= 1:  # After 2nd review total (1 existing + 1 current)
                        concept.concept_state = ConceptStateEnum.REVIEW
                        concept.graduated_at = datetime.now(timezone.utc)
                    else:
                        # Reset learning step on failure
                        concept.learning_step = 0

            # Add the review
            review = ReviewHistory(concept_name=concept_name, difficulty=difficulty)
            session.add(review)

            # Update concept stability
            concept.update_stability_from_review(difficulty)
            session.add(concept)  # Mark concept as modified

            session.commit()

    def get_all_notes(self) -> list[Note]:
        """Get all notes."""
        with self.get_session() as session:
            statement = select(Note).order_by(desc(Note.created_at))
            return list(session.exec(statement).all())

    def create_note(self, text: str) -> Note:
        """Create a new note."""
        with self.get_session() as session:
            note = Note(note_text=text)
            session.add(note)
            session.commit()
            session.refresh(note)
            return note

    def update_note(self, note_id: int, new_text: str) -> Note | None:
        """Update an existing note."""
        with self.get_session() as session:
            note = session.get(Note, note_id)
            if not note:
                return None

            note.note_text = new_text
            note.modified_at = datetime.now(timezone.utc)
            session.add(note)
            session.commit()
            session.refresh(note)
            return note

    def delete_note(self, note_id: int) -> bool:
        """Delete a note by ID."""
        with self.get_session() as session:
            note = session.get(Note, note_id)
            if not note:
                return False

            session.delete(note)
            session.commit()
            return True

    def rename_concept(self, old_name: str, new_name: str) -> bool:
        """Rename a concept."""
        with self.get_session() as session:
            # Check if new name already exists
            existing = session.exec(select(Concept).where(Concept.name == new_name)).first()
            if existing:
                msg = f"Concept '{new_name}' already exists"
                raise ValueError(msg)

            # Get the old concept
            concept = session.exec(select(Concept).where(Concept.name == old_name)).first()
            if not concept:
                msg = f"Concept '{old_name}' not found"
                raise ValueError(msg)

            # Update concept name and all related reviews
            concept.name = new_name
            session.add(concept)

            # Update review history foreign keys
            reviews = session.exec(select(ReviewHistory).where(ReviewHistory.concept_name == old_name)).all()
            for review in reviews:
                review.concept_name = new_name
                session.add(review)

            session.commit()
            return True

    def delete_concept(self, name: str) -> bool:
        """Delete a concept and all its review history."""
        with self.get_session() as session:
            concept = session.exec(select(Concept).where(Concept.name == name)).first()
            if not concept:
                return False

            # Delete all reviews first (due to foreign key constraint)
            reviews = session.exec(select(ReviewHistory).where(ReviewHistory.concept_name == name)).all()
            for review in reviews:
                session.delete(review)

            # Delete the concept
            session.delete(concept)
            session.commit()
            return True

    def _determine_difficulty_from_stability(self, stability: float | None) -> str:
        """Determine appropriate difficulty rating based on stability value."""
        if stability is not None:
            if stability >= 2.0:
                return "easy"
            elif stability >= 1.0:
                return "good"
            elif stability >= 0.7:
                return "hard"
            else:
                return "again"
        else:
            return "good"  # Default

    def set_concept_state(
        self,
        concept_name: str,
        new_state: ConceptStateEnum,
        new_stability: float | None = None,
        new_learning_step: int | None = None,
    ) -> bool:
        """Directly modify a concept's learning state and parameters."""
        with self.get_session() as session:
            concept = session.exec(select(Concept).where(Concept.name == concept_name)).first()
            if not concept:
                return False

            # Check if we need to add a review for REVIEW/RELEARNING states
            existing_reviews = session.exec(
                select(ReviewHistory).where(ReviewHistory.concept_name == concept_name)
            ).all()
            needs_initial_review = (
                new_state in [ConceptStateEnum.REVIEW, ConceptStateEnum.RELEARNING] and len(existing_reviews) == 0
            )

            # Update state
            concept.concept_state = new_state

            # Update stability if provided
            if new_stability is not None:
                concept.stability = new_stability

            # Update learning step if provided
            if new_learning_step is not None:
                concept.learning_step = new_learning_step

            # Set graduated_at when transitioning to REVIEW state
            if new_state == ConceptStateEnum.REVIEW and concept.graduated_at is None:
                concept.graduated_at = datetime.now(timezone.utc)

            # Clear graduated_at when moving away from REVIEW state
            if new_state != ConceptStateEnum.REVIEW and concept.graduated_at is not None:
                concept.graduated_at = None

            session.add(concept)
            session.commit()

            # Add initial review if needed (after committing the concept state change)
            if needs_initial_review:
                difficulty = self._determine_difficulty_from_stability(new_stability)
                # Add the initial review in a separate session to avoid interference with state transition logic
                self.add_review(concept_name, difficulty)

            return True

    def _migrate_concept_states(self) -> None:
        """Migrate existing concepts to have appropriate initial states.

        Migration logic:
        - Concepts with no review history → NEW state (default, no change needed)
        - Concepts with review history → REVIEW state (they were already being practiced)

        This is called automatically during Database initialization.
        Handles schema evolution gracefully - if new columns don't exist yet,
        SQLModel will create them with defaults.
        """
        try:
            with self.get_session() as session:
                # Get all concepts that might need migration
                # (only concepts that have reviews but are still in NEW state)
                concepts = session.exec(select(Concept)).all()

                updated_count = 0
                for concept in concepts:
                    # Check if this concept has review history
                    reviews = session.exec(
                        select(ReviewHistory).where(ReviewHistory.concept_name == concept.name)
                    ).all()

                    # If concept has reviews but is still in NEW state, migrate to LEARNING
                    # This matches the new NEW → LEARNING → REVIEW progression
                    if reviews and concept.concept_state == ConceptStateEnum.NEW:
                        concept.concept_state = ConceptStateEnum.LEARNING
                        # Set learning step based on number of successful reviews
                        successful_reviews = [r for r in reviews if r.difficulty in ["good", "easy"]]
                        concept.learning_step = len(successful_reviews)

                        # If they had enough successful reviews, graduate to REVIEW
                        # For migration, be more lenient (2+ vs 3+ for new concepts)
                        if len(successful_reviews) >= 2:
                            concept.concept_state = ConceptStateEnum.REVIEW
                            concept.graduated_at = datetime.now(timezone.utc)

                        session.add(concept)
                        updated_count += 1

                if updated_count > 0:
                    session.commit()
                    # Note: We don't print/log here to avoid output during normal operation
                    # The migration is transparent to users

        except (OperationalError, AttributeError):
            # If migration fails due to missing columns (OperationalError) or
            # other schema issues (AttributeError), continue silently.
            # The schema will be created properly by SQLModel.metadata.create_all()
            # and subsequent operations will work correctly.
            # This handles the upgrade case gracefully.
            pass
