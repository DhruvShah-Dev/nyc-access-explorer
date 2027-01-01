"""NYC Access Explorer. Run: streamlit run app/streamlit_app.py"""
import sys
from pathlib import Path

import streamlit as st

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "src")) if p not in sys.path]
import common  # noqa: E402
import views  # noqa: E402

st.set_page_config("NYC Access Explorer", "🗺️", layout="wide")
# Keep choices when a view that uses them is not on screen.
for k in list(st.session_state):
    if k.startswith(common.KEEP):
        st.session_state[k] = st.session_state[k]

a, b, c = st.columns([1, 1.95, 1.45], vertical_alignment="center")
a.markdown("### NYC Access Explorer")
view = b.segmented_control("View", list(views.VIEWS), default="Access", required=True, key="view", label_visibility="collapsed")
common.look_picker(c, view in ("Access", "Need", "Crime"))
views.VIEWS[view]()
