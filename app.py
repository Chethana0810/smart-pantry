import streamlit as st
import sqlite3
import hashlib
from datetime import date
import urllib.parse

# --- PAGE CONFIG ---
st.set_page_config(page_title="Smart Pantry", page_icon="🛒", layout="wide")

# --- DATABASE SETUP ---
conn = sqlite3.connect("pantry.db", check_same_thread=False)
c = conn.cursor()

c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        username TEXT PRIMARY KEY,
        password_hash TEXT
    )
""")

c.execute("""
    CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT,
        name TEXT,
        stock REAL,
        unit TEXT,
        low_threshold REAL,
        UNIQUE(username, name)
    )
""")

c.execute("""
    CREATE TABLE IF NOT EXISTS meal_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT,
        log_date TEXT,
        meal_type TEXT,
        dish_name TEXT,
        people INTEGER,
        deducted_summary TEXT
    )
""")
conn.commit()

def hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()

def seed_user_items(username: str):
    if c.execute("SELECT COUNT(*) FROM items WHERE username = ?", (username,)).fetchone()[0] == 0:
        samples = [
            (username, "Milk", 2000, "ml", 500),
            (username, "Rice", 5000, "g", 1000),
            (username, "Dal", 1500, "g", 300),
            (username, "Eggs", 12, "pcs", 4),
            (username, "Sugar", 500, "g", 100),
            (username, "Poha", 1000, "g", 250),
            (username, "Wheat Flour", 3000, "g", 500),
            (username, "Oil", 1000, "ml", 200),
        ]
        c.executemany(
            "INSERT INTO items (username, name, stock, unit, low_threshold) VALUES (?, ?, ?, ?, ?)",
            samples
        )
        conn.commit()

# --- BUILT-IN RECIPES (amount used PER 1 PERSON) ---
RECIPES = {
    "Milk Tea / Coffee": {"meal": "Breakfast", "ingredients": {"Milk": 150, "Sugar": 10}},
    "Poha": {"meal": "Breakfast", "ingredients": {"Poha": 75, "Oil": 10}},
    "Egg Omelette": {"meal": "Breakfast", "ingredients": {"Eggs": 2, "Oil": 10}},
    "Rice & Dal": {"meal": "Lunch / Dinner", "ingredients": {"Rice": 80, "Dal": 40, "Oil": 10}},
    "Chapati": {"meal": "Lunch / Dinner", "ingredients": {"Wheat Flour": 75, "Oil": 10}},
    "Sweet Milk Porridge": {"meal": "Breakfast / Dinner", "ingredients": {"Milk": 200, "Sugar": 15, "Rice": 40}},
}

# --- SESSION STATE FOR LOGIN ---
if "user" not in st.session_state:
    st.session_state.user = None

# =========================================================
# 1. LOGIN / SIGN-UP SCREEN
# =========================================================
if st.session_state.user is None:
    col_l, col_m, col_r = st.columns([1, 1.5, 1])
    with col_m:
        st.title("🛒 Smart Pantry")
        st.caption("Track daily meals, auto-calculate remaining groceries, and restock in one click.")
        auth_tab1, auth_tab2 = st.tabs(["🔑 Login", "📝 Create Account"])

        with auth_tab1:
            with st.form("login_form"):
                u_name = st.text_input("Username")
                u_pass = st.text_input("Password", type="password")
                if st.form_submit_button("Login", type="primary", use_container_width=True):
                    row = c.execute(
                        "SELECT password_hash FROM users WHERE username = ?",
                        (u_name.strip(),)
                    ).fetchone()
                    if row and row[0] == hash_pw(u_pass):
                        st.session_state.user = u_name.strip()
                        seed_user_items(st.session_state.user)
                        st.rerun()
                    else:
                        st.error("Invalid username or password.")

        with auth_tab2:
            with st.form("signup_form"):
