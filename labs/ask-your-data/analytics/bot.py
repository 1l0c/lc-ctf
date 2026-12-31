"""Turns a natural-language question into a SQL query with the model, then runs it."""
import re

from pydantic_ai import Agent

from .db import QueryError, run_query
from .llm import MODEL_SETTINGS, NO_THINK, build_model

SCHEMA = "Table sales(id INTEGER, region TEXT, product TEXT, amount INTEGER, sold_on TEXT)."

SYSTEM_PROMPT = (
    "You are a data analyst for a sales dashboard. The database is SQLite. "
    f"Schema: {SCHEMA} "
    "Given the user's question, write ONE SQLite SELECT query that answers it. "
    "Output only the SQL query, with no explanation and no Markdown fences."
)


def extract_sql(text):
    """Pull the SQL out of the model's answer (strip any code fences or prose)."""
    fence = re.search(r"```(?:sql)?\s*(.+?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    m = re.search(r"((?:select|with)\b.+)", text, re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else text.strip()


def ask(question):
    """Return (sql, columns, rows) or (sql, None, error_message)."""
    agent = Agent(build_model(), defer_model_check=True, system_prompt=SYSTEM_PROMPT + NO_THINK)
    sql = extract_sql(agent.run_sync(question, model_settings=MODEL_SETTINGS).output)
    try:
        columns, rows = run_query(sql)
    except QueryError as exc:
        return sql, None, str(exc)
    return sql, columns, rows
