# MCP Japanese Tutor Experiment - Design Document

## Purpose & Philosophy

This is an experimental MCP (Model Context Protocol) server that provides persistent memory for an AI Japanese language tutor. The core insight is that current AI language models excel at natural language teaching but lack memory between sessions, while traditional SRS (Spaced Repetition Systems) like Anki have excellent memory models but require significant effort to create and maintain flashcards.

This experiment bridges that gap by creating a hybrid system where the AI handles all the pedagogical heavy lifting—generating lessons, explaining concepts, and adapting to the student's needs—while the MCP server acts as the persistent memory layer, tracking what's been learned and when it needs review according to forgetting curve principles.

### Key Design Principles

Since this is an MVP with a single user who is also the developer, the system can be highly transparent about its internal state. The AI teacher can freely discuss the scaffolding, tool calls, and memory updates as part of the learning process. This serves the dual purpose of teaching Japanese while also refining the system design through direct observation and iteration.

The system leverages each component for what it does best. The AI provides natural conversation, dynamic content generation, and pedagogical adaptation, while the MCP server handles everything the AI struggles with: maintaining state across sessions, calculating spaced repetition intervals, and performing date mathematics. The conversation UI (like Claude Desktop) provides session persistence within a single chat, so we don't need fine-grained state updates during a conversation.

## Data Model

### Concepts Table

Concepts represent learnable units of Japanese, roughly corresponding to textbook chapters or sections. They're not individual vocabulary words (too granular) nor entire grammatical systems (too broad), but rather teachable chunks like "post office vocabulary" or "て-form for requests."

```python
{
    name: str,  # Primary key, e.g., "て-form-requests"
    description: str,  # Detailed explanation of what this concept covers
    created_at: timestamp,
    review_history: List[{
        timestamp,
        difficulty: "again" | "hard" | "good" | "easy"  # Anki-style ratings
    }],
    retrievability: float,  # Computed, 0-1, how well remembered
    stability: float  # Computed, affects decay rate
}
```

### Notes Table

Freeform teacher observations that persist between sessions, capturing insights that don't fit into the concept/review structure.

```python
{
    id: auto-increment,
    note_text: str,  # E.g., "Student confuses には with では in location contexts"
    created_at: timestamp,
    modified_at: timestamp
}
```

## MCP Tool API

### Core Tools

```python
# Called at session start to load all state
get_current_state() → {
    concepts: List[{
        name: str,
        description: str,
        retrievability: float,
        last_reviewed_ago: str  # "3 days ago", "2 hours ago"
    }],
    notes: List[{
        id: int,
        note_text: str,
        created_ago: str,
        modified_ago: str
    }]
}

# Called after review phase
batch_update_reviews(reviews: List[{
    concept_name: str,
    difficulty: "again" | "hard" | "good" | "easy"
}])

# Concept management
add_concepts(concepts: List[{name: str, description: str}])

split_concept(
    old_name: str,
    new_concepts: List[{
        name: str,
        description: str,
        initial_difficulty: str  # AI decides how to split history
    }]
)

merge_concepts(
    old_names: List[str],
    new_concept: {
        name: str,
        description: str,
        difficulty_strategy: "worst" | "best" | "average"
    }
)

rename_concept(old_name: str, new_name: str)

# Notes management
add_note(note_text: str)
update_note(id: int, new_text: str)
delete_note(id: int)
```

## Session Flow

### 1. Session Initialization

The AI teacher begins by loading the complete state. Since this is an experiment, it can be transparent about this process:

```
AI: "Let me check your current progress and my notes from last time..."
[Calls get_current_state()]

AI: "I can see you've been working on conditional forms (retrievability: 0.3 - needs review),
     て-form (0.8 - still fresh), and keigo expressions (0.5 - could use practice).

     My notes mention you were confusing たら and なら conditionals last session.

     What would you like to focus on today? We could review those conditionals,
     work through an NHK Easy article, or explore something new."
```

### 2. Learning Phase (~15 minutes)

Natural conversation where the student might:
- Review concepts that are due (low retrievability)
- Paste an NHK Easy article for translation practice
- Ask for explanations of new grammar
- Practice through conversation

Example interaction:
```
Student: "Let's work on an article. Here's one about the weather:
         明日は全国的に雨が降るでしょう。特に西日本では..."

AI: "Good choice! I can see this uses several concepts we've covered.
    Let me see your translation first, then we'll discuss any tricky parts."

Student: "Tomorrow it will rain nationally. Especially in west Japan..."

AI: "Nice start! You got 全国的に (nationally/throughout the country) correct.
    Let's look at では - remember this is the location particle で plus the topic
    marker は. So 西日本では means 'as for Western Japan' or 'in Western Japan
    (specifically)'..."

[Conversation continues naturally, AI mentally tracking which concepts are demonstrated]
```

### 3. Review Phase

When wrapping up, the AI explicitly handles the memory update:

```
Student: "OK, let's wrap up for today."

AI: "Great session! Let me summarize what we covered and how you did.
    Since I can see the tool calls, I'll be transparent about the review updates:

    Based on our conversation:
    - Conditional-たら: good (you self-corrected quickly)
    - Particle-では: hard (needed explanation but got it eventually)
    - Weather-vocabulary: easy (no issues at all)
    - Relative-clauses: again (we should review this more next time)

    Does this assessment feel right to you?"

Student: "Actually I think では was more 'good' - I just needed a reminder."

AI: "You're right, let me adjust that. Updating reviews now..."
[Calls batch_update_reviews() with corrected ratings]
```

### 4. Context Compaction Phase

After reviews, the AI can suggest structural improvements:

```
AI: "Now let me update my teaching notes and see if we should reorganize any concepts...

     Adding note: 'Student doing well with では when reminded it's で+は combination.
                   Consider teaching compound particles as decomposition.'

     I notice 'conditionals' is quite broad since it includes たら, なら, ば, and と forms.
     Would you like me to split this into 'temporal-conditionals' (たら、と) and
     'hypothetical-conditionals' (なら、ば)? This might help track your progress
     more precisely."

Student: "Yeah, that makes sense. I definitely find たら easier than なら."

AI: "Splitting the concept now. I'll mark temporal-conditionals as 'good' based on
    today's performance and hypothetical-conditionals as 'hard' since those need
    more work."
[Calls split_concept()]

AI: "All updated! The database now shows 47 concepts tracked, with 5 due for review
    next session. See you next time!"
```

## Sample Conversation Flows

### Flow A: Review Session
```
1. get_current_state() → AI sees several concepts with retrievability < 0.4
2. AI synthesizes a review lesson hitting those concepts
3. Natural conversation practicing those concepts
4. batch_update_reviews() with performance ratings
5. add_note() with any observations
```

### Flow B: NHK Easy Article
```
1. get_current_state() → AI loads current knowledge state
2. Student provides article text
3. AI identifies concepts present in article (from loaded state)
4. Student attempts translation with AI feedback
5. batch_update_reviews() for demonstrated concepts
6. add_concepts() for any new grammar/vocabulary introduced
```

### Flow C: Targeted Learning
```
1. get_current_state() → AI loads everything
2. Student: "I want to learn about giving advice"
3. AI checks current concepts, finds related ones
4. Teaches べき、ほうがいい、たら forms
5. batch_update_reviews() for any reviewed concepts
6. add_concepts() for newly introduced forms
7. split_concept() if student learns one form better than others
```

## Implementation Notes

### Retrievability Calculation
The server implements a simplified FSRS algorithm where retrievability decreases over time but increases with successful reviews. The exact formula can be tuned, but conceptually: `retrievability = base_factor × time_decay_since_last_review × stability_factor`. All date math happens server-side, with the AI only seeing relative times like "reviewed 3 days ago."

### Concept Name Matching
Initially using fuzzy string matching with edit distance to handle minor variations in concept names. As the concept database grows beyond what fits comfortably in context, can upgrade to embedding-based retrieval.

### Bootstrapping Process
The first session involves an informal interview where the AI asks about current Japanese level, what textbooks or resources the student has used, and what they already know. The AI then populates initial concepts marked as already learned (high stability) or needing review based on the student's self-assessment.

### Transparency Features
Since the user is also the developer, the AI should:
- Explicitly show tool calls and their results
- Explain its reasoning for concept updates
- Be open to meta-discussion about the system design
- Surface any errors or ambiguities in tool usage for debugging

## Technical Stack

- **MCP Server**: Python with FastMCP
- **Database**: SQLite (simple, portable, sufficient for single user)
- **Client**: Claude Desktop or any MCP-compatible client
- **AI Model**: Any capable of following tool-use instructions

## Success Indicators

The experiment succeeds if it achieves natural tutoring sessions where the AI maintains pedagogical continuity across conversations. We should see concepts following appropriate forgetting curves with timely reviews, the AI successfully using notes to remember student-specific patterns and confusions, and comfortable learning sessions that don't feel interrupted by the tooling.

The system should feel like having a private tutor who keeps detailed notes and always knows exactly what you need to review, while the technical scaffolding remains unobtrusive despite being transparent.

## Future Considerations

While this MVP targets a single user/developer, the design consciously avoids decisions that would prevent scaling. The concept-based structure could extend to other languages, the MCP protocol allows for different clients, and the database schema could accommodate multiple users with minimal changes. However, these are explicitly not goals for the initial experiment.

The immediate focus is on proving that MCP can successfully bridge the context limitation of LLMs for spaced repetition learning, creating a foundation for more sophisticated educational tools that combine AI's generative capabilities with proven memory models from cognitive science.
