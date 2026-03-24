"""
1_Chat.py — AI Trainer chat interface.
Loads conversation history from SQLite and streams user/assistant messages.
"""

import streamlit as st
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.database import get_recent_messages
from core.trainer import ask_trainer, get_last_context_json

st.set_page_config(page_title="AI Trainer Chat — HealthMind", page_icon="💬", layout="wide")

# Import sidebar from app.py
try:
    from app import render_sidebar, check_api_key
    render_sidebar()
    api_ok = check_api_key()
except Exception:
    api_ok = bool(os.getenv("ANTHROPIC_API_KEY"))


st.title("💬 AI Trainer Chat")
st.caption("Ask your personal health coach anything. Responses are grounded in your actual data.")


def load_history() -> list[dict]:
    """Load the last 20 messages from the database."""
    try:
        return get_recent_messages(limit=20)
    except Exception as exc:
        st.error(f"Could not load chat history: {exc}")
        return []


def display_history(messages: list[dict]) -> None:
    """Render all historical messages as chat bubbles."""
    for msg in messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])


# Load and display history on every render
history = load_history()
display_history(history)

# Context window expander (transparency)
with st.expander("🔍 Context sent to Claude (transparency)", expanded=False):
    st.caption("This is the anonymized health summary injected into every prompt.")
    try:
        ctx_json = get_last_context_json()
        st.code(ctx_json, language="json")
    except Exception as exc:
        st.warning(f"Could not build context: {exc}")

# Chat input
if not api_ok:
    st.info("Configure your ANTHROPIC_API_KEY in `.env` to start chatting.")
else:
    user_input = st.chat_input("Ask your trainer something…")
    if user_input:
        # Display user message immediately
        with st.chat_message("user"):
            st.markdown(user_input)

        # Get and display assistant response
        with st.chat_message("assistant"):
            with st.spinner("Thinking…"):
                try:
                    # ask_trainer saves both user and assistant messages internally
                    reply = ask_trainer(user_input)
                    st.markdown(reply)
                except EnvironmentError as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(f"API error: {exc}")
