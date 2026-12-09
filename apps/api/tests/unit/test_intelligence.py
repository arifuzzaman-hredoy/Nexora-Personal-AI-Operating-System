"""Unit tests for the universal AI intelligence source routing."""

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
    has_action_intent,
    has_programming_context,
)


def test_general_question_uses_general_source() -> None:
    source = classify_intelligence("What do you know about Bangladesh?")
    assert source.source == GENERAL
    assert source.category == GENERAL_KNOWLEDGE


def test_personal_question_uses_personal_source() -> None:
    source = classify_intelligence("What do you know about me?")
    assert source.source == PERSONAL
    assert source.category == PERSONAL_CATEGORY


def test_personal_markers_force_personal_source() -> None:
    source = classify_intelligence("What do you know about my skills?")
    assert source.source == PERSONAL


def test_empty_message_is_general() -> None:
    source = classify_intelligence("   ")
    assert source.source == GENERAL
    assert source.category == GENERAL_KNOWLEDGE


# ---- programming / general knowledge must not retrieve personal memory ----


@pytest.mark.parametrize(
    "message",
    [
        "Explain Docker containers.",
        "Explain binary search in Python.",
        "What is set theory?",
        "How do I set up Docker on Ubuntu?",
        "Write Python code to add two numbers.",
        "Explain quantum computing in Bangla.",
        "How does a magnet change poles?",
        "Who invented the World Wide Web?",
        "What does this address mean?",
    ],
)
def test_general_and_programming_questions_stay_general(message: str) -> None:
    source = classify_intelligence(message)
    assert source.source == GENERAL, message
    assert has_action_intent(message) is False, message


def test_programming_category() -> None:
    source = classify_intelligence("Explain binary search in Python.")
    assert source.category == PROGRAMMING
    assert has_programming_context("Explain binary search in Python.") is True


# ---- action intent: real execution requests -------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "change my theme to dark",
        "Please create a task for tomorrow.",
        "Can you update my preferences?",
        "delete this note",
        "schedule a meeting with my team",
        "pause my automation",
    ],
)
def test_action_requests_are_detected(message: str) -> None:
    assert has_action_intent(message) is True, message
    source = classify_intelligence(message)
    assert source.source == PERSONAL, message


def test_action_category() -> None:
    source = classify_intelligence("change my theme to dark")
    assert source.category == ACTION


# ---- personal / project / mixed -------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "What do you know about me?",
        "Remind me of my tasks for today.",
        "What is my current learning progress?",
        "Summarize my portfolio projects.",
        "What should I focus on today?",
    ],
)
def test_personal_questions_retrieve_personal_context(message: str) -> None:
    source = classify_intelligence(message)
    assert source.source == PERSONAL, message


def test_project_question_uses_project_category() -> None:
    source = classify_intelligence("What is the status of my TaskFlow project?")
    assert source.source == PERSONAL
    assert source.category in (PROJECT, MIXED, PERSONAL_CATEGORY)


def test_mixed_personal_general_question() -> None:
    source = classify_intelligence(
        "Which DevOps skills should I learn next based on my current experience?"
    )
    assert source.source == PERSONAL
    assert source.category == MIXED


def test_mixed_action_with_personal_context() -> None:
    source = classify_intelligence("Please update my task list with today's classes.")
    assert source.source == PERSONAL
    assert source.category == MIXED


def test_explain_kubernetes_relating_to_my_projects_is_mixed() -> None:
    source = classify_intelligence(
        "Explain Kubernetes and tell me how it relates to my projects."
    )
    assert source.source == PERSONAL
    assert source.category == MIXED
