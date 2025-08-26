"""Database utilities and helper functions."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import platformdirs
from sqlalchemy import desc
from sqlmodel import Session, SQLModel, create_engine, select

from .models import Concept, Note, ReviewHistory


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

    def get_session(self) -> Session:
        """Get a database session."""
        return Session(self.engine)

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

    def create_concept(self, name: str, description: str) -> Concept:
        """Create a new concept."""
        with self.get_session() as session:
            concept = Concept(name=name, description=description)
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
