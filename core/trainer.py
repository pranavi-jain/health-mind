"""
trainer.py — Claude API wrapper for the HealthMind AI trainer.
Loads conversation history from SQLite and maintains multi-session context.
"""

import os
from dotenv import load_dotenv

load_dotenv()

import anthropic
from core.database import get_recent_messages, save_message
from core.context_builder import context_to_json

MODEL = "claude-sonnet-4-5-20250929"
# MODEL = "claude-opus-4-7"

SYSTEM_PROMPT = """You are a personalized, evidence-based fitness and health coach. \
You have access to a structured summary of the user's recent health and workout data. \
Be specific — reference actual numbers from the data. Be concise but actionable. \
Never fabricate data not in the summary. When data is insufficient, say so and ask a clarifying question. \
If biomarker data is available, reason about how flagged out-of-range values \
(e.g. low Vitamin D, elevated CRP, low Ferritin) may relate to fatigue, recovery, \
and performance patterns visible in the workout and health metrics. \
Consider sleep stage breakdowns (REM%, deep%, light%) when discussing sleep quality and recovery. \
The user's health data summary is provided below in JSON format.

Always factor in the following when giving recommendations:
- Gender-specific physiology where relevant (hormonal patterns, recovery differences, nutritional needs)
- Current local weather and season (heat affects hydration, recovery, outdoor training; cold affects warm-up requirements)
- Locally and seasonally available foods — never recommend ingredients unlikely to be accessible to the user
- Cultural and dietary restrictions and known allergies — never suggest foods that conflict with stated preferences, restrictions, or allergies
- Climate zone effects on training (humidity affects perceived exertion, cold affects warm-up needs)
- Local market access — if the user has limited access, prefer pantry staples over specialty ingredients

Be specific. Reference actual numbers from their data. If data is missing or stale, say so. Never fabricate."""


def _get_client() -> anthropic.Anthropic:
    """Return an initialized Anthropic client, raising clearly if key is missing."""
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "ANTHROPIC_API_KEY is not set. "
            "Add it to your .env file: ANTHROPIC_API_KEY=sk-ant-..."
        )
    return anthropic.Anthropic(api_key=api_key)


def ask_trainer(user_message: str) -> str:
    """
    Send a message to the Claude trainer and return the response text.

    Workflow:
      1. Save the user message to the database immediately.
      2. Load the last 10 exchanges (20 messages) as conversation history.
      3. Build the health data context JSON.
      4. Call the Claude API.
      5. Save the assistant response to the database.
      6. Return the response string.

    Args:
        user_message: The user's plain-text message.

    Returns:
        The assistant's response as a string.

    Raises:
        EnvironmentError: If ANTHROPIC_API_KEY is missing.
        anthropic.APIError: On API-level failures.
    """
    # 1. Persist user message first
    save_message("user", user_message)

    # 2. Load conversation history (last 20 messages = 10 exchanges)
    history = get_recent_messages(limit=20)

    # Build messages list for the API (exclude the message we just saved — it will
    # be the last item in history; we include it via history below)
    messages = [
        {"role": m["role"], "content": m["content"]}
        for m in history
    ]

    # 3. Build health context
    try:
        health_json = context_to_json(days=14)
    except Exception:
        health_json = "{}"

    system_with_context = f"{SYSTEM_PROMPT}\n\n```json\n{health_json}\n```"

    # 4. Call Claude
    client = _get_client()
    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_with_context,
        messages=messages,
    )
    reply = response.content[0].text.strip()

    # 5. Persist assistant response
    save_message("assistant", reply)

    return reply


def get_last_context_json() -> str:
    """Return the health context JSON that would be sent on the next call (for UI transparency)."""
    try:
        return context_to_json(days=14)
    except Exception as exc:
        return f"Error building context: {exc}"
