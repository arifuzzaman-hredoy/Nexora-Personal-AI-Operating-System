# mypy: ignore-errors
"""Intelligence source routing for the master AI orchestrator (Phase 7).

NEXORA must behave like a general-purpose AI assistant, not only a
personal-memory search backend.

Sources:
- ``general``   — the question is answered from the AI provider's general
                  knowledge (science, tech, general facts, reasoning). Personal
                  memory is not required and must not gate the answer.
- ``personal``  — the question depends on owner-scoped information (profile,
                  memories, projects, skills, goals). Memory retrieval is used.

Categories refine the source for observability/tests without inventing a
second routing system:
``general_knowledge``, ``programming``, ``personal``, ``project``,
``action``, ``mixed``.

Classification philosophy (Objective A3 hardening):
- Word-boundary matching only — naive substrings produced false positives
  ("set theory" → action, "add up" → action, "address" contains "add").
- Action intent requires a mutating verb *plus* an imperative/request/object
  context ("change my theme", "please create a task"); how-to and explanatory
  phrasing ("how to set up Docker", "explain how magnets change poles") is
  not an action on owner data.
- Programming/code-generation contexts are general unless they explicitly
  target owner data ("add a task to my list").
- Uncertain cases fail safely: anything plausibly owner-scoped resolves to
  ``personal`` (read-only, owner-isolated retrieval), everything else to
  ``general``. Retrieval never authorizes anything by itself.

The owner is never an instruction source: retrieved memory is always treated
as untrusted context by the orchestrator.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

GENERAL = "general"
PERSONAL = "personal"

GENERAL_KNOWLEDGE = "general_knowledge"
PROGRAMMING = "programming"
PERSONAL_CATEGORY = "personal"
PROJECT = "project"
ACTION = "action"
MIXED = "mixed"

_PERSONAL_MARKERS = (
    "about me",
    "know about me",
    "tell me about me",
    "who am i",
    "what do you know about me",
    "my profile",
    "my memory",
    "my memories",
    "my skills",
    "my skill",
    "my projects",
    "my project",
    "my goals",
    "my goal",
    "my career",
    "my learning",
    "my life",
    "my preferences",
    "my preference",
    "my plans",
    "my plan",
    "my notes",
    "my note",
    "my tasks",
    "my task",
    "my health",
    "my fitness",
    "my finance",
    "my money",
    "my budget",
    "my education",
    "my studies",
    "my study",
    "my exams",
    "my exam",
    "my college",
    "my courses",
    "my course",
    "my current",
    "learning progress",
    "my experience",
    "my progress",
    "my situation",
    "my background",
    "my context",
    "my roadmap",
    "my resume",
    "my cv",
    "my portfolio",
    "my github",
    "my job",
    "my interview",
    "based on my",
    "for my exam",
    "should i learn",
    "what should i",
    "i am a student",
    "i'm a student",
    # Banglish (Roman Bangla) owner-scoped phrasings.
    "amar naam",
    "amar bishoye",
    "amar somporke",
    "amake ki cheno",
    "amar porashona",
    "amar project",
    "amar skills",
    "amar lokkho",
    "amar college",
    "amar exam",
    "ami ki kori",
    # Bangla script owner-scoped phrasings.
    "আমার সম্পর্কে",
    "আমাকে চেনো",
    "আমার পড়াশোনা",
    "আমার প্রজেক্ট",
    "আমার দক্ষতা",
    "আমি কি করি",
)

# Owner-project mentions. Possessive-less mentions ("latest release of
# TaskFlow") still benefit from project context; purely definitional
# questions ("what is Docker?") never match these.
_PROJECT_MARKERS = (
    "my project",
    "my projects",
    "nexora",
    "taskflow",
    "life planning platform",
    "hredoy portfolio",
    "my portfolio",
    "terraform infrastructure",
)

_PROGRAMMING_MARKERS = (
    "python",
    "javascript",
    "typescript",
    "code",
    "function",
    "programming",
    "docker",
    "devops",
    "kubernetes",
    "linux command",
    "shell script",
    "sql query",
    "fastapi",
    "next.js",
    "react",
    "algorithm",
    "binary search",
    "bug fix",
    "debug",
    "compile",
    "variable",
    "loop",
    "api endpoint",
)

# Mutating verbs that can act on owner data. Content-generation verbs
# (write, explain, describe, send a message...) are deliberately excluded:
# "write a poem" / "explain Docker" are general requests, not executions.
_ACTION_VERBS = (
    "change",
    "create",
    "update",
    "delete",
    "remove",
    "edit",
    "add",
    "set",
    "schedule",
    "cancel",
    "enable",
    "disable",
    "pause",
    "resume",
    "archive",
    "rename",
    "reschedule",
    "complete",
    "assign",
    "make",
)

_ACTION_VERB_RE = re.compile(r"\b(" + "|".join(_ACTION_VERBS) + r")\b")
_REQUEST_PREFIX_RE = re.compile(
    r"\b(please|can you|could you|would you|will you|help me|i want you to|"
    r"i need you to|i'd like you to|let's|kindly)\b"
)
_QUESTION_PREFIX_RE = re.compile(
    r"^\s*(what|why|how|when|where|who|which|is|are|do|does|can|explain|describe|tell me about)\b"
)
# Explanatory/how-to frames that must not be read as execution requests.
_EXPLANATORY_RE = re.compile(
    r"\b(how (to|does|do|is|are)|explain|describe|what (is|are|does)|why does|meaning of)\b"
)
# Fixed phrases where an action verb is idiomatic, not imperative.
_IDIOMATIC_PHRASES = (
    "set up",
    "setting up",
    "set theory",
    "make sense",
    "add up",
    "change of",
    "added value",
)
# Code-generation objects: "add a function", "create a script" are content
# requests unless they also reference owner data ("my", "task list"...).
_CODE_OBJECT_RE = re.compile(
    r"\b(function|script|program|code|algorithm|loop|variable|numbers?|array|list comprehension)\b"
)
_OWNER_OBJECT_RE = re.compile(r"\b(my|the|this|that)\s+\w+(s)?\b")

# Bangla/Banglish action phrasings (verb + ask-form). Checked verbatim so
# content-generation uses ("ekta kobita banao" = make me a poem) stay general.
_BANGLA_ACTION_PHRASES = (
    "change koro",
    "update koro",
    "delete koro",
    "add koro",
    "create koro",
    "task banao",
    "note banao",
    "list banao",
    "theme change koro",
    "muche dao",
    "sariye dao",
    "poriborton koro",
    "পরিবর্তন করো",
    "মুছে দাও",
    "যোগ করো",
    "হালনাগাদ করো",
    "সেট করো",
)

_BANGLISH_TOKENS = frozenset(
    {
        "ami", "amar", "amake", "tumi", "tomi", "apni", "ki", "keno", "kobe",
        "kothay", "korbo", "koro", "koren", "bolo", "bolen", "achi", "ache",
        "hobe", "hobo", "chai", "jante", "somporke", "bishoye", "valobashi",
        "dhonnobad", "ekhono", "ekhon", "ajke", "kalke",
    }
)
_BENGALI_SCRIPT_RE = re.compile(r"[\u0980-\u09ff]")


def detect_language(message: str) -> str:
    """Classify the reply language: ``bn`` (Bangla script), ``banglish``
    (Roman Bangla), or ``en`` (default). Deterministic; no model call."""
    text = message or ""
    if _BENGALI_SCRIPT_RE.search(text):
        return "bn"
    tokens = set(re.findall(r"[a-z]+", text.lower()))
    if len(tokens & _BANGLISH_TOKENS) >= 2:
        return "banglish"
    return "en"


def _marker_in(text: str, marker: str) -> bool:
    """Substring match for script markers; word-boundary match for ASCII ones
    (so "my task" cannot fire inside "my TaskFlow", "code" not in "decode")."""
    if marker.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(marker) + r"(?![a-z0-9])", text) is not None
    return marker in text


def _contains_marker(text: str, markers: tuple[str, ...]) -> bool:
    return any(_marker_in(text, marker) for marker in markers)


def is_personal_question(message: str) -> bool:
    text = (message or "").lower()
    if not text.strip():
        return False
    return _contains_marker(text, _PERSONAL_MARKERS)


def has_project_context(message: str) -> bool:
    text = (message or "").lower()
    if not text.strip():
        return False
    return _contains_marker(text, _PROJECT_MARKERS)


def has_programming_context(message: str) -> bool:
    text = (message or "").lower()
    if not text.strip():
        return False
    return _contains_marker(text, _PROGRAMMING_MARKERS)


@dataclass(frozen=True, slots=True)
class IntelligenceSource:
    source: str  # GENERAL | PERSONAL
    category: str = GENERAL_KNOWLEDGE

    @property
    def is_personal(self) -> bool:
        return self.source == PERSONAL

    @property
    def is_action(self) -> bool:
        return self.category in (ACTION, MIXED)


def has_action_intent(message: str) -> bool:
    """True when the message asks for a change/create/update/delete operation
    on owner data — not when it merely *mentions* such verbs.

    Requires a mutating verb plus at least one of:
    - imperative position (verb opens the request, allowing "please"),
    - an explicit request prefix ("please", "can you", "I want you to"...),
    - a determiner/possessive object owned by the user ("change *my* theme",
      "create *a* task", "delete *this* note").
    Explanatory frames and code-generation objects veto the action reading
    unless owner data is explicitly referenced.
    """
    raw = (message or "").lower()
    text = raw.strip()
    if not text:
        return False
    if any(phrase in text for phrase in _BANGLA_ACTION_PHRASES):
        return True
    for phrase in _IDIOMATIC_PHRASES:
        text = text.replace(phrase, " ")

    verb = _ACTION_VERB_RE.search(text)
    if verb is None:
        return False

    has_owner_object = bool(_OWNER_OBJECT_RE.search(text))
    # "add two numbers" / "create a function": verb + code object, no owner ref.
    if _CODE_OBJECT_RE.search(text) and not re.search(r"\bmy\b", text):
        return False

    # Explanatory question framing with no request prefix and no owner object
    # is a knowledge question ("how does X change Y?"), not an execution.
    if (
        _EXPLANATORY_RE.search(text)
        and not _REQUEST_PREFIX_RE.search(text)
        and not has_owner_object
    ):
        return False

    # Imperative position: optional request word(s), then the verb.
    imperative = re.match(
        r"^\s*(please\s+|kindly\s+)*(" + "|".join(_ACTION_VERBS) + r")\b", text
    )
    if imperative:
        # A leading question word was already handled above; a bare imperative
        # to mutate code objects was vetoed above. Everything else executes.
        return True

    if _REQUEST_PREFIX_RE.search(text):
        return verb.start() > 0  # verb follows the request framing
    if has_owner_object:
        # "change my theme", "schedule the meeting", "update this note" —
        # somewhere in a non-explanatory turn. Questions like "what is my
        # task?" carry no mutating verb, so they never reach here.
        return not (_QUESTION_PREFIX_RE.match(text) and not re.search(r"\bmy\b", text))
    return False


def classify_intelligence(message: str) -> IntelligenceSource:
    """Return the intelligence source required to answer ``message``."""
    text = (message or "").lower()
    if not text.strip():
        return IntelligenceSource(source=GENERAL, category=GENERAL_KNOWLEDGE)

    personal = is_personal_question(message)
    project = has_project_context(message)
    programming = has_programming_context(message)
    action = has_action_intent(message)

    if action and (personal or project):
        return IntelligenceSource(source=PERSONAL, category=MIXED)
    if action:
        return IntelligenceSource(source=PERSONAL, category=ACTION)
    if project and personal and not programming:
        # Personal only through project markers ("my project", TaskFlow...)
        # → project category, not mixed. Programming present → mixed below.
        non_project_markers = tuple(
            m for m in _PERSONAL_MARKERS if m not in ("my project", "my projects", "my portfolio")
        )
        lowered = text
        if not _contains_marker(lowered, non_project_markers):
            return IntelligenceSource(source=PERSONAL, category=PROJECT)
    if personal and (programming or project):
        return IntelligenceSource(source=PERSONAL, category=MIXED)
    if personal:
        return IntelligenceSource(source=PERSONAL, category=PERSONAL_CATEGORY)
    if project:
        # Project questions need owner-scoped project context to be useful.
        return IntelligenceSource(source=PERSONAL, category=PROJECT)
    if programming:
        return IntelligenceSource(source=GENERAL, category=PROGRAMMING)
    return IntelligenceSource(source=GENERAL, category=GENERAL_KNOWLEDGE)
