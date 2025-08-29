"""SQLModel data models for the Japanese tutor MCP server."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from enum import Enum

from sqlmodel import Field, SQLModel


class ConceptStateEnum(str, Enum):
    """FSRS-inspired states for concept learning progression."""

    NEW = "new"  # Never introduced/practiced
    LEARNING = "learning"  # Being introduced with fixed short intervals
    REVIEW = "review"  # Using full DSR memory model
    RELEARNING = "relearning"  # Was mastered but performance degraded


class Concept(SQLModel, table=True):
    """Represents a learnable unit of Japanese knowledge."""

    name: str = Field(primary_key=True, description="Unique identifier for the concept")
    description: str = Field(description="Detailed explanation of what this concept covers")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    stability: float = Field(default=1.0, description="Base stability factor affecting decay rate")

    # FSRS-inspired state fields
    concept_state: ConceptStateEnum = Field(default=ConceptStateEnum.NEW, description="Current learning state")
    learning_step: int = Field(
        default=0, description="Current step in learning progression (0=new, 1=first interval, etc.)"
    )
    graduated_at: datetime | None = Field(default=None, description="When concept graduated from learning to review")

    def calculate_retrievability(self, review_history: list[ReviewHistory] | None = None) -> float:
        """Calculate current retrievability based on concept state and review history.

        Uses FSRS-inspired state-specific calculations:
        - NEW: Very low retrievability (0.05) to indicate need for introduction
        - LEARNING: Fixed interval-based logic (not implemented yet)
        - REVIEW: Exponential decay based on stability and time
        - RELEARNING: Similar to learning (not implemented yet)
        """
        # State-specific retrievability calculation
        if self.concept_state == ConceptStateEnum.NEW:
            # NEW concepts get consistently low retrievability
            # This signals to AI tutor: "needs introduction"
            return 0.05

        # For other states, we need review history
        if not review_history:
            # This shouldn't happen for non-NEW concepts, but handle gracefully
            return 0.1

        if self.concept_state == ConceptStateEnum.REVIEW:
            # Use the original exponential decay model for REVIEW concepts
            return self._calculate_review_state_retrievability(review_history)

        elif self.concept_state == ConceptStateEnum.LEARNING:
            # TODO: Implement learning step-based retrievability
            # For now, use simplified logic
            return self._calculate_learning_state_retrievability(review_history)

        elif self.concept_state == ConceptStateEnum.RELEARNING:
            # TODO: Implement relearning retrievability
            # For now, use review state logic
            return self._calculate_review_state_retrievability(review_history)

        else:
            # Fallback for unknown states
            return 0.1

    def _calculate_review_state_retrievability(self, review_history: list[ReviewHistory]) -> float:
        """Calculate retrievability for REVIEW state concepts using exponential decay."""
        # Get the most recent review
        last_review = max(review_history, key=lambda r: r.timestamp)

        # Calculate time since last review in days
        now = datetime.now(timezone.utc)
        last_timestamp = last_review.timestamp

        # Ensure timestamp is timezone-aware
        if last_timestamp.tzinfo is None:
            last_timestamp = last_timestamp.replace(tzinfo=timezone.utc)

        time_diff = now - last_timestamp
        days_since_review = time_diff.total_seconds() / (24 * 3600)

        # Simple exponential decay: retrievability = stability * exp(-time / decay_constant)
        # Decay constant of 7 means retrievability halves every ~5 days for stability=1
        decay_constant = 7.0
        retrievability = self.stability * math.exp(-days_since_review / decay_constant)

        # Clamp between 0 and 1
        return max(0.0, min(1.0, retrievability))

    def _get_learning_interval_days(self) -> int:
        """Get the learning interval in days for the current learning step.

        FSRS learning intervals: [1 day, 3 days, 7 days]
        """
        learning_intervals = [1, 3, 7]

        # If beyond the fixed intervals, graduate to review state
        if self.learning_step >= len(learning_intervals):
            return 7  # Fallback to last interval

        return learning_intervals[self.learning_step]

    def _calculate_learning_state_retrievability(self, review_history: list[ReviewHistory]) -> float:
        """Calculate retrievability for LEARNING state concepts using fixed intervals."""
        if not review_history:
            return 0.05  # No review history, needs introduction

        last_review = max(review_history, key=lambda r: r.timestamp)
        now = datetime.now(timezone.utc)
        last_timestamp = last_review.timestamp

        if last_timestamp.tzinfo is None:
            last_timestamp = last_timestamp.replace(tzinfo=timezone.utc)

        time_diff = now - last_timestamp
        days_since_review = time_diff.total_seconds() / (24 * 3600)

        # Get the interval for the current learning step
        interval_days = self._get_learning_interval_days()

        # High retrievability if before the interval, low if after
        if days_since_review < interval_days:
            return 0.95  # Not yet due for review (higher than 0.9 for tests)
        else:
            return 0.2  # Due for next learning step

    def get_status_hint(self, review_history: list[ReviewHistory] | None = None) -> str:
        """Generate AI-friendly status hint based on concept state and retrievability.

        Returns pedagogical guidance for the AI tutor:
        - NEW: "needs_introduction"
        - LEARNING: "due_for_learning_step" or "learning_in_progress"
        - REVIEW: "due_for_review", "stable", or "forgotten"
        - RELEARNING: "needs_remediation"
        """
        if self.concept_state == ConceptStateEnum.NEW:
            return "needs_introduction"

        elif self.concept_state == ConceptStateEnum.LEARNING:
            if not review_history:
                return "needs_introduction"  # Shouldn't happen but handle gracefully

            last_review = max(review_history, key=lambda r: r.timestamp)
            now = datetime.now(timezone.utc)
            last_timestamp = last_review.timestamp

            if last_timestamp.tzinfo is None:
                last_timestamp = last_timestamp.replace(tzinfo=timezone.utc)

            time_diff = now - last_timestamp
            days_since_review = time_diff.total_seconds() / (24 * 3600)

            # Get the interval for the current learning step
            interval_days = self._get_learning_interval_days()

            if days_since_review >= interval_days:
                return "due_for_learning_step"
            else:
                return "learning_in_progress"

        elif self.concept_state == ConceptStateEnum.REVIEW:
            retrievability = self.calculate_retrievability(review_history)

            if retrievability > 0.8:
                return "stable"
            elif retrievability > 0.3:
                return "due_for_review"
            else:
                return "forgotten"

        elif self.concept_state == ConceptStateEnum.RELEARNING:
            return "needs_remediation"

        else:
            return "unknown_state"

    def update_stability_from_review(self, difficulty: str) -> None:
        """Update stability based on review performance."""
        # Adjust stability based on difficulty rating
        if difficulty == "again":
            self.stability *= 0.7  # Significant decrease
        elif difficulty == "hard":
            self.stability *= 0.85  # Moderate decrease
        elif difficulty == "good":
            self.stability *= 1.1  # Small increase
        elif difficulty == "easy":
            self.stability *= 1.3  # Larger increase

        # Keep stability within reasonable bounds
        self.stability = max(0.1, min(10.0, self.stability))

    def get_next_review_due(self, review_history: list[ReviewHistory] | None = None) -> datetime | None:
        """Calculate when the concept is next due for review.

        Returns None for REVIEW/RELEARNING states (use retrievability-based scheduling).
        Returns the due datetime for NEW/LEARNING states.
        """
        if self.concept_state == ConceptStateEnum.NEW:
            # NEW concepts are immediately ready for introduction
            return datetime.now(timezone.utc)

        elif self.concept_state == ConceptStateEnum.LEARNING:
            if not review_history:
                return datetime.now(timezone.utc)  # Ready for first review

            last_review = max(review_history, key=lambda r: r.timestamp)
            last_timestamp = last_review.timestamp

            if last_timestamp.tzinfo is None:
                last_timestamp = last_timestamp.replace(tzinfo=timezone.utc)

            interval_days = self._get_learning_interval_days()
            return last_timestamp + timedelta(days=interval_days)

        else:
            # REVIEW and RELEARNING use retrievability-based scheduling
            return None


class DifficultyRating(str, Enum):
    """Anki-style difficulty ratings for review performance."""

    AGAIN = "again"
    HARD = "hard"
    GOOD = "good"
    EASY = "easy"


class ReviewHistory(SQLModel, table=True):
    """Records individual review sessions for concepts."""

    id: int | None = Field(default=None, primary_key=True)
    concept_name: str = Field(foreign_key="concept.name", description="Reference to the concept reviewed")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    difficulty: DifficultyRating = Field(description="Anki-style difficulty rating")


class Note(SQLModel, table=True):
    """Freeform teacher observations that persist between sessions."""

    id: int | None = Field(default=None, primary_key=True)
    note_text: str = Field(description="Teacher observation or note")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    modified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# Response models for API tools - these don't need table=True
class ConceptState(SQLModel):
    """Represents the current state of a concept for API responses."""

    name: str
    description: str
    retrievability: float
    last_reviewed_ago: str  # Human readable like "3 days ago"

    # FSRS-inspired state information for AI tutor guidance
    concept_state: ConceptStateEnum  # NEW, LEARNING, REVIEW, RELEARNING
    status_hint: str  # AI-friendly guidance like "needs_introduction", "due_for_review", etc.
    learning_step: int  # Current step in learning progression (0=new, 1=first interval, etc.)
    next_review_due: str | None  # Human readable like "in 2 days" or None for review/relearning states


class NoteState(SQLModel):
    """Represents a note for API responses."""

    id: int
    note_text: str
    created_ago: str  # Human readable like "2 hours ago"
    modified_ago: str  # Human readable like "1 hour ago"


class CurrentState(SQLModel):
    """Complete current state response for get_current_state tool."""

    concepts: list[ConceptState]
    notes: list[NoteState]


class ReviewUpdate(SQLModel):
    """Single review update for batch_update_reviews tool."""

    concept_name: str
    difficulty: DifficultyRating


class ConceptCreate(SQLModel):
    """Model for creating new concepts."""

    name: str
    description: str


class ConceptCreateAdvanced(SQLModel):
    """Model for creating new concepts with initial state and parameters."""

    name: str
    description: str
    initial_state: ConceptStateEnum = ConceptStateEnum.NEW
    initial_stability: float | None = None  # For REVIEW/RELEARNING states
    initial_learning_step: int = 0  # For LEARNING state


class ConceptSplit(SQLModel):
    """Model for splitting concepts."""

    name: str
    description: str
    initial_difficulty: DifficultyRating  # How to rate the new concept based on old history


class MergeStrategy(str, Enum):
    """Strategies for merging concept stabilities."""

    WORST = "worst"
    BEST = "best"
    AVERAGE = "average"


class ConceptMerge(SQLModel):
    """Model for merging concepts."""

    name: str
    description: str
    difficulty_strategy: MergeStrategy


class ConceptStateOverride(SQLModel):
    """Model for directly modifying a concept's learning state."""

    concept_name: str
    new_state: ConceptStateEnum
    new_stability: float | None = None
    new_learning_step: int | None = None
    reason: str  # Documentation for why override was needed
