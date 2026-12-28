import streamlit as st
import sqlite3
import hashlib
from datetime import date
import urllib.parse
from google import genai

# --- PAGE CONFIG ---
st.set_page_config(page_title="Smart Pantry", page_icon="🛒", layout="wide")

# --- DATABASE SETUP ---
conn = sqlite3.connect("pantry_v2.db", check_same_thread=False)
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
            samples,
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
                        (u_name.strip(),),
                    ).fetchone()
                    if row and row[0] == hash_pw(u_pass):
                        st.session_state.user = u_name.strip()
                        seed_user_items(st.session_state.user)
                        st.rerun()
                    else:
                        st.error("Invalid username or password.")

        with auth_tab2:
            with st.form("signup_form"):
                new_u = st.text_input("Choose a Username")
                new_p = st.text_input("Choose a Password", type="password")
                if st.form_submit_button("Create Account", use_container_width=True):
                    if not new_u.strip() or not new_p:
                        st.warning("Please enter both a username and password.")
                    else:
                        try:
                            c.execute(
                                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                                (new_u.strip(), hash_pw(new_p)),
                            )
                            conn.commit()
                            seed_user_items(new_u.strip())
                            st.success("Account created! Switch to the Login tab to sign in.")
                        except sqlite3.IntegrityError:
                            st.error("That username is already taken.")
    st.stop()

# =========================================================
# 2. LOGGED-IN DASHBOARD
# =========================================================
current_user = st.session_state.user

top_l, top_r = st.columns([4, 1])
top_l.title(f"🛒 {current_user}'s Smart Pantry")
if top_r.button("🚪 Logout", use_container_width=True):
    st.session_state.user = None
    st.session_state.chat_history = []
    st.rerun()

rows = c.execute(
    "SELECT id, name, stock, unit, low_threshold FROM items WHERE username = ? ORDER BY name",
    (current_user,),
).fetchall()
stock_map = {name: stock for _, name, stock, _, _ in rows}
unit_map = {name: unit for _, name, _, unit, _ in rows}

low_count = sum(1 for _, _, s, _, t in rows if s <= t)
m1, m2, m3 = st.columns(3)
m1.metric("Total Grocery Items", len(rows))
m2.metric("Low Stock Alerts", low_count)
m3.metric("Today's Date", date.today().strftime("%d %b %Y"))

st.divider()

tab_meal, tab_pantry, tab_add, tab_recipes, tab_ai = st.tabs([
    "🍽️ Log Meal",
    "📦 My Pantry & Restock",
    "➕ Add Grocery",
    "💡 Suggested Recipes",
    "🤖 AI Chef",
])

# --- TAB 1: LOG MEAL & CALCULATION PREVIEW ---
with tab_meal:
    st.subheader("Log Today's Meal")
    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([1.5, 2.5, 1.2, 1.5])
        meal_type = c1.selectbox("Meal", ["Breakfast", "Lunch", "Dinner"])
        dish_name = c2.selectbox("Dish Prepared", list(RECIPES.keys()))
        people = c3.number_input("No. of People", min_value=1, max_value=25, value=2, step=1)
        log_date = c4.date_input("Date", value=date.today())

        st.markdown("**Ingredient Calculation (Before → After):**")
        ingredients = RECIPES[dish_name]["ingredients"]
        summary_parts = []
        for ing, qty_per_person in ingredients.items():
            used = qty_per_person * people
            before = stock_map.get(ing, 0)
            after = max(0, before - used)
            u = unit_map.get(ing, "")
            icon = "✅" if before >= used else "⚠️"
            st.write(f"{icon} **{ing}:** {before:.0f} {u} − **{used} {u}** → **{after:.0f} {u} remaining**")
            summary_parts.append(f"{ing} -{used}{u}")

        if st.button("✅ Log Meal & Update Pantry", type="primary"):
            for ing, qty_per_person in ingredients.items():
                total_used = qty_per_person * people
                c.execute(
                    "UPDATE items SET stock = MAX(0, stock - ?) WHERE username = ? AND name = ?",
                    (total_used, current_user, ing),
                )
            c.execute(
                "INSERT INTO meal_logs (username, log_date, meal_type, dish_name, people, deducted_summary) VALUES (?, ?, ?, ?, ?, ?)",
                (current_user, log_date.isoformat(), meal_type, dish_name, people, ", ".join(summary_parts)),
            )
            conn.commit()
            st.success(f"Logged {meal_type}: {dish_name} for {people} people! Pantry stock updated.")
            st.rerun()

    st.markdown("### 📝 Recent Meals Logged")
    logs = c.execute(
        "SELECT log_date, meal_type, dish_name, people, deducted_summary FROM meal_logs WHERE username = ? ORDER BY id DESC LIMIT 10",
        (current_user,),
    ).fetchall()
    if logs:
        for l_date, l_meal, l_dish, l_people, l_sum in logs:
            st.write(f"• **{l_date}** — *{l_meal}*: **{l_dish}** ({l_people} people) | Used: `{l_sum}`")
    else:
        st.caption("No meals logged yet.")

# --- TAB 2: PANTRY INVENTORY & QUICK RESTOCK ---
with tab_pantry:
    st.subheader("Your Pantry Stock")
    if not rows:
        st.info("Your pantry is empty. Use the **Add Grocery** tab to add items.")
    for item_id, name, stock, unit, low_threshold in rows:
        is_low = stock <= low_threshold
        badge = "🔴 Low Stock" if is_low else "🟢 In Stock"
        with st.container(border=True):
            col1, col2, col3 = st.columns([2.2, 1.8, 3])
            with col1:
                st.markdown(f"### {name}")
                st.caption(f"{badge} • Alert below {low_threshold:.0f} {unit}")
            with col2:
                st.metric("Remaining", f"{stock:.0f} {unit}")
            with col3:
                query = urllib.parse.quote(name)
                b1, b2 = st.columns(2)
                b1.link_button("Instamart", f"https://www.swiggy.com/instamart/search?query={query}", use_container_width=True)
                b2.link_button("BigBasket", f"https://www.bigbasket.com/ps/?q={query}", use_container_width=True)
                b3, b4 = st.columns(2)
                b3.link_button("Zepto", f"https://www.zeptonow.com/search?query={query}", use_container_width=True)
                b4.link_button("Blinkit", f"https://blinkit.com/s/?q={query}", use_container_width=True)
                if st.button(f"+ Restock (+500 {unit})", key=f"restock_{item_id}", use_container_width=True):
                    c.execute("UPDATE items SET stock = stock + 500 WHERE id = ?", (item_id,))
                    conn.commit()
                    st.rerun()

# --- TAB 3: CLEAN ADD GROCERY FORM ---
with tab_add:
    st.subheader("Add a New Grocery Item")
    with st.container(border=True):
        with st.form("add_grocery_form", clear_on_submit=True):
            f1, f2 = st.columns(2)
            new_name = f1.text_input("Grocery Item Name (e.g., Curd, Onions)")
            new_unit = f2.selectbox("Unit", ["g", "ml", "pcs", "kg", "L"])
            f3, f4 = st.columns(2)
            new_stock = f3.number_input("Starting Stock Quantity", min_value=1.0, value=1000.0)
            new_threshold = f4.number_input("Low Stock Alert Level", min_value=0.0, value=250.0)
            if st.form_submit_button("➕ Add to My Pantry", type="primary"):
                if new_name.strip():
                    try:
                        c.execute(
                            "INSERT INTO items (username, name, stock, unit, low_threshold) VALUES (?, ?, ?, ?, ?)",
                            (current_user, new_name.strip(), new_stock, new_unit, new_threshold),
                        )
                        conn.commit()
                        st.success(f"Added **{new_name.strip()}** ({new_stock:.0f} {new_unit}) to your pantry!")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("This item is already in your pantry.")
                else:
                    st.warning("Please enter an item name.")

# --- TAB 4: SUGGESTED RECIPES ---
with tab_recipes:
    st.subheader("Suggested Recipes & Quantity Calculator")
    calc_people = st.slider("Calculate ingredients for how many people?", 1, 15, 2)
    r_cols = st.columns(2)
    for idx, (r_name, r_info) in enumerate(RECIPES.items()):
        r_ings = r_info["ingredients"]
        max_servings = min(int(stock_map.get(ing, 0) // qty) for ing, qty in r_ings.items())
        can_make = max_servings >= calc_people
        with r_cols[idx % 2]:
            with st.container(border=True):
                st.markdown(f"**{r_name}** — {'🟢 Ready' if can_make else '🔴 Low Stock'}")
                st.caption(f"{r_info['meal']} • Can serve up to **{max_servings} people** right now")
                for ing, qty in r_ings.items():
                    needed = qty * calc_people
                    have = stock_map.get(ing, 0)
                    u = unit_map.get(ing, "")
                    st.write(f"{'✅' if have >= needed else '⚠️'} **{ing}:** need **{needed} {u}** (have {have:.0f} {u})")

# --- TAB 5: AI CHEF CHAT ---
with tab_ai:
    st.subheader("🤖 Ask AI Chef (Recipes & Groceries)")
    st.caption("Ask what you can cook with your current stock, or what groceries to buy for any dish.")

    if "GEMINI_API_KEY" not in st.secrets:
        st.warning("Add `GEMINI_API_KEY` in Streamlit App Settings → Secrets to enable the AI Chef.")
    else:
        client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])

        if "chat_history" not in st.session_state:
            st.session_state.chat_history = []

        pantry_summary = ", ".join(
            [f"{name}: {stock:.0f} {unit}" for _, name, stock, unit, _ in rows]
        )

        for msg in st.session_state.chat_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        if prompt := st.chat_input("e.g., What can I make for dinner for 4 people?"):
            st.session_state.chat_history.append({"role": "user", "content": prompt})
            with st.chat_message("user"):
                st.markdown(prompt)

            system_prompt = (
                f"You are a helpful Smart Pantry assistant. "
                f"The user's current pantry inventory is: {pantry_summary}. "
                f"Suggest practical recipes, exact ingredient quantities for the number of people requested, "
                f"and clearly list any missing groceries they should order on Instamart/BigBasket/Zepto/Blinkit.\n\n"
                f"User question: {prompt}"
            )

                       with st.chat_message("assistant"):
                with st.spinner("Thinking..."):
                    try:
                        response = client.models.generate_content(
                            model="gemini-3.8-flash",
                            contents=system_prompt,
                        )
                        reply = response.text
                        st.markdown(reply)
                        st.session_state.chat_history.append({"role": "assistant", "content": reply})
                    except Exception:
                        st.warning("AI Chef is temporarily busy right now. Please try asking again in a few seconds!")

                    try:
                        response = client.models.generate_content(
                            model="gemini-3.8-flash",
                            contents=system_prompt,
                        )
                        reply = response.text
                        st.markdown(reply)
                        st.session_state.chat_history.append({"role": "assistant", "content": reply})
                    except Exception:
                        st.warning("AI Chef is temporarily busy right now. Please try asking again in a few seconds!")

                    reply = response.text
                    st.markdown(reply)

            st.session_state.chat_history.append({"role": "assistant", "content": reply})
