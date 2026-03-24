"""
app.py — HealthMind Streamlit entrypoint.
Initializes the database and renders the sidebar for all pages.
"""

import os
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

# Must be the first Streamlit call
st.set_page_config(
    page_title="HealthMind",
    page_icon="🏋️",
    layout="wide",
    initial_sidebar_state="expanded",
)

from core.database import init_db, get_profile, get_last_import_date


def check_api_key() -> bool:
    """Check whether the Anthropic API key is present and show an error if not."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        st.error(
            "**ANTHROPIC_API_KEY is not set.**\n\n"
            "Create a `.env` file in the project root with:\n"
            "```\nANTHROPIC_API_KEY=sk-ant-...\n```\n"
            "Then restart the app with `streamlit run app.py`."
        )
        return False
    return True


def render_sidebar() -> None:
    """Render the persistent sidebar with app info, nav, and data freshness."""
    with st.sidebar:
        st.title("🏋️ HealthMind")
        st.caption("Local AI Health Trainer")
        st.divider()

        # Current user
        try:
            profile = get_profile()
            if profile and profile.get("name"):
                st.success(f"👤 {profile['name']}")
        except Exception:
            pass

        st.subheader("Navigation")
        st.page_link("pages/1_Chat.py", label="💬 AI Trainer Chat", icon="💬")
        st.page_link("pages/2_Upload.py", label="📤 Import Data", icon="📤")
        st.page_link("pages/3_Dashboard.py", label="📊 Dashboard", icon="📊")
        st.page_link("pages/4_Profile.py", label="👤 Profile", icon="👤")

        st.divider()
        st.subheader("Data Freshness")
        try:
            hevy_date = get_last_import_date("hevy")
            samsung_date = get_last_import_date("samsung")
            st.caption(f"Hevy: {hevy_date or 'No data'}")
            st.caption(f"Samsung Health: {samsung_date or 'No data'}")
        except Exception:
            st.caption("No data imported yet.")

        st.divider()
        st.caption("🔒 All data stays on your device.\nOnly anonymized summaries reach Claude.")


def main() -> None:
    """Initialize the app and render the home page."""
    # Init DB on every startup (idempotent)
    try:
        init_db()
    except Exception as exc:
        st.error(f"Failed to initialize database: {exc}")
        return

    check_api_key()
    render_sidebar()

    # Home page content
    st.title("🏋️ Welcome to HealthMind")
    st.markdown(
        """
        **Your local, privacy-first AI health trainer.**

        | Page | What you can do |
        |------|----------------|
        | 💬 **AI Trainer Chat** | Ask your coach anything about your health & workouts |
        | 📤 **Import Data** | Upload Hevy or Samsung Health CSV exports |
        | 📊 **Dashboard** | Visualize your progress and trends |
        | 👤 **Profile** | Set your goals and preferences |

        > All your data is stored locally in SQLite — nothing is shared except
        > an anonymized summary sent to Claude when you chat.
        """
    )


if __name__ == "__main__":
    main()
else:
    # When Streamlit loads this as a multi-page app entrypoint
    try:
        init_db()
    except Exception:
        pass
    render_sidebar()
