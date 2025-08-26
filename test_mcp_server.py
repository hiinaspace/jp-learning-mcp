#!/usr/bin/env python3
"""Manual test script for the Japanese Tutor MCP Server."""

from jp_learning_mcp.models import ConceptCreate, ReviewUpdate
from jp_learning_mcp.server import (
    add_concepts,
    add_note,
    batch_update_reviews,
    get_current_state,
)


def main():
    """Test the MCP server functionality."""
    print("🇯🇵 Testing Japanese Tutor MCP Server")
    print("=" * 40)

    # Test 1: Get initial state (should be empty)
    print("\n1. Getting initial state...")
    state = get_current_state.fn()
    print(f"   Concepts: {len(state.concepts)}")
    print(f"   Notes: {len(state.notes)}")

    # Test 2: Add some concepts
    print("\n2. Adding concepts...")
    concepts = [
        ConceptCreate(name="て-form", description="Using て-form for requests and connections"),
        ConceptCreate(name="particles-は-が", description="Topic marker は vs subject marker が"),
        ConceptCreate(name="keigo-basics", description="Basic honorific and humble forms"),
    ]
    result = add_concepts.fn(concepts)
    print(f"   Result: {result}")

    # Test 3: Add a teacher note
    print("\n3. Adding teacher note...")
    note_result = add_note.fn("Student tends to confuse は and が in complex sentences")
    print(f"   Result: {note_result}")

    # Test 4: Get state after additions
    print("\n4. Getting state after additions...")
    state = get_current_state.fn()
    print(f"   Concepts: {len(state.concepts)}")
    for concept in state.concepts:
        print(f"     - {concept.name}: {concept.retrievability:.2f} retrievability, {concept.last_reviewed_ago}")
    print(f"   Notes: {len(state.notes)}")
    for note in state.notes:
        print(f"     - #{note.id}: {note.note_text[:50]}... ({note.created_ago})")

    # Test 5: Batch update reviews
    print("\n5. Updating reviews...")
    reviews = [
        ReviewUpdate(concept_name="て-form", difficulty="good"),
        ReviewUpdate(concept_name="particles-は-が", difficulty="hard"),
        ReviewUpdate(concept_name="keigo-basics", difficulty="easy"),
    ]
    review_result = batch_update_reviews.fn(reviews)
    print(f"   Result: {review_result}")

    # Test 6: Get final state
    print("\n6. Getting final state...")
    state = get_current_state.fn()
    print("   Concepts after review:")
    for concept in state.concepts:
        print(f"     - {concept.name}: {concept.retrievability:.2f} retrievability, {concept.last_reviewed_ago}")

    print("\n✅ MCP Server test completed successfully!")


if __name__ == "__main__":
    main()
