"""The order of the in-app FAQ: groups and their questions.

The texts live in i18n (`faq.<group>.title`, `faq.<group>.<question>.q` and `.a`);
this list is the only place that says what is shown and in which order.
"""

from __future__ import annotations

from guppi.i18n import t

FAQ_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "start",
        (
            "capture",
            "sentences",
            "voice",
            "undo",
            "modes",
            "where",
        ),
    ),
    (
        "entries",
        (
            "find",
            "edit",
            "status",
            "categories",
            "move",
            "recurring",
            "cues",
            "shopping",
            "attach",
        ),
    ),
    (
        "planning",
        (
            "overview",
            "calendar",
            "reminders",
            "planner",
            "planbar",
            "planai",
        ),
    ),
    (
        "ai",
        (
            "ask",
            "help",
            "focus",
            "research",
            "prompt",
            "review",
            "meeting",
            "speakers",
            "screen",
            "deleted",
        ),
    ),
    (
        "stats",
        (
            "entries",
            "costs",
            "speed",
        ),
    ),
    (
        "settings",
        (
            "save",
            "secrets",
            "language",
            "autostart",
        ),
    ),
    (
        "models",
        (
            "roles",
            "slow",
            "offline",
            "speech",
            "colibri",
            "cloud",
        ),
    ),
    (
        "data",
        (
            "storage",
            "backup",
            "mail",
            "calendar",
            "atlassian",
            "mcp",
            "privacy",
        ),
    ),
)


def build_faq() -> dict:
    """The FAQ in the current language, in the order of FAQ_GROUPS."""
    return {
        "subtitle": t("faq.subtitle"),
        "groups": [
            {
                "key": group,
                "title": t(f"faq.{group}.title"),
                "items": [
                    {
                        "key": question,
                        "question": t(f"faq.{group}.{question}.q"),
                        "answer": t(f"faq.{group}.{question}.a"),
                    }
                    for question in questions
                ],
            }
            for group, questions in FAQ_GROUPS
        ],
    }
