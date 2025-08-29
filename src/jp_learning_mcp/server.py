"""Japanese Tutor MCP Server - Main server implementation with FastMCP."""

from __future__ import annotations

import statistics

from fastmcp import FastMCP
from sqlmodel import select
from thefuzz import fuzz

from .database import Database, get_human_readable_future_time, get_human_readable_time
from .models import (
    Concept,
    ConceptCreate,
    ConceptCreateAdvanced,
    ConceptMerge,
    ConceptSplit,
    ConceptState,
    ConceptStateOverride,
    CurrentState,
    NoteState,
    ReviewUpdate,
)

# Initialize FastMCP server
mcp = FastMCP("JapaneseTutorMCP")

# Initialize database
db = Database()


@mcp.tool
def get_current_state() -> CurrentState:
    """Load complete learning state with all concepts and notes.

    Returns current retrievability for all concepts with human-readable timestamps,
    plus all teacher notes. Called at session start to initialize AI context.
    """
    # Get all concepts and calculate their current state
    concepts = db.get_all_concepts()
    concept_states = []

    for concept in concepts:
        # Get review history for this concept
        review_history = db.get_review_history(concept.name)
        retrievability = concept.calculate_retrievability(review_history)

        # Get human-readable time since last review
        if review_history:
            last_review = max(review_history, key=lambda r: r.timestamp)
            last_reviewed_ago = get_human_readable_time(last_review.timestamp)
        else:
            last_reviewed_ago = "never reviewed"

        # Get next review due time if applicable
        next_review_dt = concept.get_next_review_due(review_history)
        next_review_due = get_human_readable_future_time(next_review_dt) if next_review_dt else None

        concept_states.append(
            ConceptState(
                name=concept.name,
                description=concept.description,
                retrievability=retrievability,
                last_reviewed_ago=last_reviewed_ago,
                concept_state=concept.concept_state,
                status_hint=concept.get_status_hint(review_history),
                learning_step=concept.learning_step,
                next_review_due=next_review_due,
            )
        )

    # Get all notes
    notes = db.get_all_notes()
    note_states = []

    for note in notes:
        note_states.append(
            NoteState(
                id=note.id,
                note_text=note.note_text,
                created_ago=get_human_readable_time(note.created_at),
                modified_ago=get_human_readable_time(note.modified_at),
            )
        )

    return CurrentState(concepts=concept_states, notes=note_states)


@mcp.tool
def batch_update_reviews(reviews: list[ReviewUpdate]) -> str:
    """Update review history for multiple concepts after a learning session.

    Args:
        reviews: List of concept names with their difficulty ratings

    Returns:
        Summary of updates made
    """
    if not reviews:
        return "No reviews provided"

    updated_count = 0
    errors = []

    for review in reviews:
        try:
            db.add_review(review.concept_name, review.difficulty)
            updated_count += 1
        except ValueError as e:
            errors.append(str(e))

    result = f"Updated {updated_count} concept review(s)"
    if errors:
        result += f". Errors: {'; '.join(errors)}"

    return result


@mcp.tool
def add_concepts(concepts: list[ConceptCreate]) -> str:
    """Create new learnable concepts.

    Args:
        concepts: List of concepts to create with names and descriptions

    Returns:
        Summary of concepts created
    """
    if not concepts:
        return "No concepts provided"

    created_count = 0
    errors = []

    for concept in concepts:
        try:
            db.create_concept(concept.name, concept.description)
            created_count += 1
        except Exception as e:
            errors.append(f"{concept.name}: {e!s}")

    result = f"Created {created_count} new concept(s)"
    if errors:
        result += f". Errors: {'; '.join(errors)}"

    return result


def _validate_advanced_concept(concept: ConceptCreateAdvanced) -> str | None:
    """Validate parameters for advanced concept creation. Returns error message or None."""
    if concept.initial_state in ["review", "relearning"] and concept.initial_stability is None:
        return f"{concept.name}: REVIEW/RELEARNING states require initial_stability"

    if concept.initial_stability is not None and concept.initial_stability <= 0:
        return f"{concept.name}: initial_stability must be positive"

    if concept.initial_learning_step < 0 or concept.initial_learning_step > 2:
        return f"{concept.name}: initial_learning_step must be 0, 1, or 2"

    return None


@mcp.tool
def add_concepts_advanced(concepts: list[ConceptCreateAdvanced]) -> str:
    """Create new learnable concepts with initial states and parameters.

    Allows creating concepts in different initial states:
    - NEW: Default state, needs introduction (default)
    - LEARNING: Concept in learning phase with fixed intervals
    - REVIEW: Concept using spaced repetition (requires initial stability)
    - RELEARNING: Concept that was mastered but needs review

    Args:
        concepts: List of concepts with initial state parameters

    Returns:
        Summary of concepts created
    """
    if not concepts:
        return "No concepts provided"

    created_count = 0
    errors = []

    for concept in concepts:
        try:
            # Validate parameters
            validation_error = _validate_advanced_concept(concept)
            if validation_error:
                errors.append(validation_error)
                continue

            # Create concept with parameters
            db_concept = db.create_concept(
                name=concept.name,
                description=concept.description,
                initial_state=concept.initial_state,
                initial_stability=concept.initial_stability,
                initial_learning_step=concept.initial_learning_step,
            )

            # For REVIEW/RELEARNING concepts, add an initial review to establish history
            # LEARNING concepts don't need an initial review - they'll get reviews through normal progression
            if concept.initial_state in ["review", "relearning"]:
                difficulty = "good"  # Default to good performance

                # Adjust difficulty based on stability
                if concept.initial_stability is not None:
                    if concept.initial_stability >= 2.0:
                        difficulty = "easy"  # High stability = easy recall
                    elif concept.initial_stability < 0.7:
                        difficulty = "hard"  # Low stability = difficult recall

                # Add the initial review to establish history
                db.add_review(db_concept.name, difficulty)

            created_count += 1

        except Exception as e:
            errors.append(f"{concept.name}: {e!s}")

    result = f"Created {created_count} advanced concept(s)"
    if errors:
        result += f". Errors: {'; '.join(errors)}"

    return result


@mcp.tool
def add_note(note_text: str) -> str:
    """Add a teacher note for future sessions.

    Args:
        note_text: The observation or note to record

    Returns:
        Confirmation with note ID
    """
    note = db.create_note(note_text)
    return f"Added note #{note.id}: {note_text}"


@mcp.tool
def update_note(note_id: int, new_text: str) -> str:
    """Update an existing note.

    Args:
        note_id: ID of the note to update
        new_text: New text for the note

    Returns:
        Confirmation or error message
    """
    note = db.update_note(note_id, new_text)
    if note:
        return f"Updated note #{note_id}: {new_text}"
    else:
        return f"Note #{note_id} not found"


@mcp.tool
def delete_note(note_id: int) -> str:
    """Delete a note by ID.

    Args:
        note_id: ID of the note to delete

    Returns:
        Confirmation or error message
    """
    success = db.delete_note(note_id)
    if success:
        return f"Deleted note #{note_id}"
    else:
        return f"Note #{note_id} not found"


@mcp.tool
def rename_concept(old_name: str, new_name: str) -> str:
    """Rename an existing concept.

    Args:
        old_name: Current name of the concept
        new_name: New name for the concept

    Returns:
        Confirmation or error message
    """
    try:
        success = db.rename_concept(old_name, new_name)
        if success:
            return f"Renamed concept '{old_name}' to '{new_name}'"
        else:
            return f"Concept '{old_name}' not found"
    except ValueError as e:
        return f"Error: {e!s}"


@mcp.tool
def split_concept(old_name: str, new_concepts: list[ConceptSplit]) -> str:
    """Split one concept into multiple new concepts, distributing review history.

    Args:
        old_name: Name of the concept to split
        new_concepts: List of new concepts to create from the split

    Returns:
        Summary of the split operation
    """
    # First verify the old concept exists
    old_concept = db.get_concept_by_name(old_name)
    if not old_concept:
        return f"Concept '{old_name}' not found"

    if not new_concepts:
        return "No new concepts provided"

    # Create new concepts
    created = []
    for new_concept in new_concepts:
        try:
            concept = db.create_concept(new_concept.name, new_concept.description)

            # Set initial stability based on old concept and initial difficulty
            old_stability = old_concept.stability
            if new_concept.initial_difficulty == "easy":
                new_stability = old_stability * 1.2  # Better than average
            elif new_concept.initial_difficulty == "good":
                new_stability = old_stability  # Same as original
            elif new_concept.initial_difficulty == "hard":
                new_stability = old_stability * 0.8  # Worse than average
            else:  # again
                new_stability = old_stability * 0.5  # Much worse

            # Update the concept's stability in database using its name
            with db.get_session() as session:
                # Get the concept fresh from this session
                fresh_concept = session.exec(select(Concept).where(Concept.name == concept.name)).first()
                if fresh_concept:
                    fresh_concept.stability = new_stability
                    session.add(fresh_concept)
                    session.commit()

            # Add initial review based on split assessment
            db.add_review(concept.name, new_concept.initial_difficulty)
            created.append(concept.name)

        except Exception as e:
            return f"Error creating concept '{new_concept.name}': {e!s}"

    # Delete old concept
    db.delete_concept(old_name)

    return f"Split '{old_name}' into {len(created)} concepts: {', '.join(created)}"


def _calculate_merged_stability(stabilities: list[float], strategy: str) -> float:
    """Calculate merged stability based on strategy."""
    if strategy == "worst":
        return min(stabilities)
    elif strategy == "best":
        return max(stabilities)
    else:  # average
        return statistics.mean(stabilities)


def _stability_to_difficulty(stability: float) -> str:
    """Convert stability to difficulty rating."""
    if stability >= 1.5:
        return "easy"
    elif stability >= 1.0:
        return "good"
    elif stability >= 0.7:
        return "hard"
    else:
        return "again"


@mcp.tool
def merge_concepts(old_names: list[str], new_concept: ConceptMerge) -> str:
    """Merge multiple concepts into a single new concept.

    Args:
        old_names: Names of concepts to merge
        new_concept: The new concept to create from the merge

    Returns:
        Summary of the merge operation
    """
    if len(old_names) < 2:
        return "Need at least 2 concepts to merge"

    # Get all old concepts and verify they exist
    old_concepts = []
    for name in old_names:
        concept = db.get_concept_by_name(name)
        if not concept:
            return f"Concept '{name}' not found"
        old_concepts.append(concept)

    # Calculate merged stability
    stabilities = [c.stability for c in old_concepts]
    merged_stability = _calculate_merged_stability(stabilities, new_concept.difficulty_strategy)

    # Create new concept
    try:
        concept = db.create_concept(new_concept.name, new_concept.description)

        # Update stability in database using its name
        with db.get_session() as session:
            # Get the concept fresh from this session
            fresh_concept = session.exec(select(Concept).where(Concept.name == concept.name)).first()
            if fresh_concept:
                fresh_concept.stability = merged_stability
                session.add(fresh_concept)
                session.commit()

        # Add initial review based on merged stability
        initial_difficulty = _stability_to_difficulty(merged_stability)
        db.add_review(concept.name, initial_difficulty)

    except Exception as e:
        return f"Error creating merged concept: {e!s}"

    # Delete old concepts
    for name in old_names:
        db.delete_concept(name)

    return f"Merged {len(old_names)} concepts ({', '.join(old_names)}) into '{new_concept.name}'"


@mcp.tool
def set_concept_state(override: ConceptStateOverride) -> str:
    """Directly modify a concept's learning state and parameters.

    This tool allows overriding the algorithm's assessment when the AI tutor
    or student determines that a concept's state doesn't match its actual mastery.

    Args:
        override: State override parameters including concept name, new state,
                  optional stability and learning step, plus reason for override

    Returns:
        Confirmation or error message
    """
    try:
        # Validate parameters
        if override.new_state in ["review", "relearning"] and override.new_stability is None:
            return "Error: REVIEW/RELEARNING states require new_stability parameter"

        if override.new_stability is not None and override.new_stability <= 0:
            return "Error: new_stability must be positive"

        if override.new_learning_step is not None and (
            override.new_learning_step < 0 or override.new_learning_step > 2
        ):
            return "Error: new_learning_step must be 0, 1, or 2"

        # Apply the state override
        success = db.set_concept_state(
            concept_name=override.concept_name,
            new_state=override.new_state,
            new_stability=override.new_stability,
            new_learning_step=override.new_learning_step,
        )

        if not success:
            return f"Concept '{override.concept_name}' not found"
        else:
            # Log the override reason (we could store this in a separate table in the future)
            return f"Updated concept '{override.concept_name}' to {override.new_state.value} state. Reason: {override.reason}"

    except Exception as e:
        return f"Error updating concept state: {e!s}"


@mcp.tool
def batch_set_concept_states(overrides: list[ConceptStateOverride]) -> str:
    """Modify multiple concepts' learning states in a batch operation.

    Args:
        overrides: List of state override parameters

    Returns:
        Summary of updates made
    """
    if not overrides:
        return "No overrides provided"

    updated_count = 0
    errors = []

    for override in overrides:
        try:
            # Validate parameters for each override
            if override.new_state in ["review", "relearning"] and override.new_stability is None:
                errors.append(f"{override.concept_name}: REVIEW/RELEARNING states require new_stability")
                continue

            if override.new_stability is not None and override.new_stability <= 0:
                errors.append(f"{override.concept_name}: new_stability must be positive")
                continue

            if override.new_learning_step is not None and (
                override.new_learning_step < 0 or override.new_learning_step > 2
            ):
                errors.append(f"{override.concept_name}: new_learning_step must be 0, 1, or 2")
                continue

            # Apply the state override
            success = db.set_concept_state(
                concept_name=override.concept_name,
                new_state=override.new_state,
                new_stability=override.new_stability,
                new_learning_step=override.new_learning_step,
            )

            if success:
                updated_count += 1
            else:
                errors.append(f"{override.concept_name}: concept not found")

        except Exception as e:
            errors.append(f"{override.concept_name}: {e!s}")

    result = f"Updated {updated_count} concept state(s)"
    if errors:
        result += f". Errors: {'; '.join(errors)}"

    return result


def find_similar_concept(name: str, threshold: int = 80) -> str | None:
    """Find a concept with similar name using fuzzy matching.

    Args:
        name: Name to search for
        threshold: Minimum similarity score (0-100)

    Returns:
        Name of most similar concept if found, None otherwise
    """
    concepts = db.get_all_concepts()

    best_match = None
    best_score = 0

    for concept in concepts:
        score = fuzz.ratio(name.lower(), concept.name.lower())
        if score > best_score and score >= threshold:
            best_score = score
            best_match = concept.name

    return best_match


if __name__ == "__main__":
    mcp.run()
