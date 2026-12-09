"""Intent-classification evaluation set (Mission 4.5 — reasoning eval).

Deterministic classifier accuracy over a curated multilingual set. This is a
routing evaluation only: it asserts source/category decisions, never model
output quality (which needs a live provider and is verified separately).
"""

from __future__ import annotations

import pytest
from app.ai.intelligence import (
    ACTION,
    GENERAL,
    GENERAL_KNOWLEDGE,
    MIXED,
    PERSONAL,
    PERSONAL_CATEGORY,
    PROGRAMMING,
    PROJECT,
    classify_intelligence,
)

# (message, expected_source, expected_category_or_None)
CASES: list[tuple[str, str, str | None]] = [
    ("What do you know about Bangladesh?", GENERAL, GENERAL_KNOWLEDGE),
    ("Who invented the World Wide Web?", GENERAL, GENERAL_KNOWLEDGE),
    ("Explain Docker containers.", GENERAL, PROGRAMMING),
    ("Write Python code to add two numbers.", GENERAL, PROGRAMMING),
    ("What do you know about me?", PERSONAL, PERSONAL_CATEGORY),
    ("Summarize my portfolio projects.", PERSONAL, None),
    ("What is the status of my TaskFlow project?", PERSONAL, PROJECT),
    ("change my theme to dark", PERSONAL, ACTION),
    ("Please create a task for tomorrow.", PERSONAL, ACTION),
    (
        "Which DevOps skills should I learn next based on my current experience?",
        PERSONAL,
        MIXED,
    ),
    ("Explain Kubernetes and tell me how it relates to my projects.", PERSONAL, MIXED),
    ("Banglay bolo, Bangladesh somporke ki jano?", GENERAL, None),
    ("Amar bishoye tumi ki jano?", PERSONAL, None),
    ("আমার প্রজেক্ট সম্পর্কে বলো", PERSONAL, None),
    ("How do I set up Docker on Ubuntu?", GENERAL, PROGRAMMING),
    ("What is set theory?", GENERAL, None),
]


@pytest.mark.parametrize(("message", "source", "category"), CASES)
def test_intent_eval_case(message: str, source: str, category: str | None) -> None:
    result = classify_intelligence(message)
    assert result.source == source, message
    if category is not None:
        assert result.category == category, message


def test_intent_eval_overall_accuracy() -> None:
    correct = 0
    for message, source, category in CASES:
        result = classify_intelligence(message)
        ok = result.source == source and (category is None or result.category == category)
        correct += int(ok)
    accuracy = correct / len(CASES)
    assert accuracy == 1.0, f"intent eval accuracy {accuracy:.2f} ({correct}/{len(CASES)})"
