"""Importing this package registers every skill.

Order matters for phrases: the first match wins, so the catch-all "open ..." in
`opening` comes last.
"""

from . import (  # noqa: F401
    learning,
    system,
    windows_control,
    keyboard,
    media,
    planner,
    recording,
    mail,
    web,
    writing,
    documents,
    coding,
    screen,
    questions,
    files,
    opening,
)
