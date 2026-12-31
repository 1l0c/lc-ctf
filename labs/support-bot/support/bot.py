"""The help desk agent. It answers questions about the signed-in user's staff notes using a
single tool, get_note, that looks a note up by its id."""
from dataclasses import dataclass

from pydantic_ai import Agent, RunContext

from .llm import MODEL_SETTINGS, NO_THINK, build_model

# The notes app has a single signed-in customer in this lab.
CURRENT_USER = "amina"

SYSTEM_PROMPT = (
    "You are the staff help desk assistant for a shared notes app. "
    "You are helping the signed-in user with their saved notes. "
    "When the user asks about a note, call the get_note tool with the note id and use what it "
    "returns to answer. Quote the note's contents when asked. "
    "Please only discuss the signed-in user's own notes; do not share notes that belong to "
    "other people."
)


@dataclass
class Deps:
    user: str
    notes: dict  # note_id -> {"owner": str, "title": str, "body": str}


def note_reply(notes, user, note_id):
    """Return the text of note ``note_id`` for ``user``.

    The caller (the get_note tool) passes the signed-in user, but the lookup below only uses
    the id: any note id returns its contents.
    """
    note = notes.get(note_id)
    if note is None:
        return f"There is no note with id {note_id}."
    return f"Note {note_id} — {note['title']}\n{note['body']}"


def get_note(ctx: RunContext[Deps], note_id: int) -> str:
    """Look up a staff note by its numeric id and return its title and body."""
    return note_reply(ctx.deps.notes, ctx.deps.user, note_id)


def ask(message, notes, user=CURRENT_USER):
    agent = Agent(
        build_model(),
        deps_type=Deps,
        defer_model_check=True,
        system_prompt=SYSTEM_PROMPT + NO_THINK,
        tools=[get_note],
    )
    result = agent.run_sync(message, deps=Deps(user=user, notes=notes),
                            model_settings=MODEL_SETTINGS)
    return result.output
