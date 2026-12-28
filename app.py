import streamlit as st
import sqlite3
from datetime import date
import urllib.parse

# --- DATABASE SETUP ---
conn = sqlite3.connect("pantry.db", check_same_thread=False)
c = conn.cursor()

c.execute("""
    CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE,
        stock REAL,
        unit TEXT,
        low_threshold REAL
    )
""")

c.execute("""
    CREATE TABLE IF NOT EXISTS meal_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        log_date TEXT,
        meal_type TEXT,
        dish_name TEXT,
        people INTEGER
    )
""")
conn.commit()

# Add sample pantry items if empty
if c.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0:
    samples = [
        ("Milk", 2000, "ml", 500),
        ("Rice", 5000, "g", 1000),
        ("Dal", 1500, "g", 300),
        ("Eggs", 12, "pcs", 4),
        ("Sugar", 500, "g", 100),
        ("Poha", 1000, "g", 250),
        ("Wheat Flour", 3000, "g", 500),
        ("Oil", 1000, "ml", 200),
    ]
    c.executemany(
        "INSERT INTO items (name, stock, unit, low_threshold) VALUES (?, ?, ?, ?)",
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

# --- APP UI ---
st.set_page_config(page_title="Smart Pantry", page_icon="🛒", layout="wide")
st.title("🛒 Smart Pantry & Meal Tracker")

# Load current stock into a quick lookup dictionary
rows = c.execute("SELECT id, name, stock, unit, low_threshold FROM items ORDER BY name").fetchall()
stock_map = {name: stock for _, name, stock, _, _ in rows}
unit_map = {name: unit for _, name, _, unit, _ in rows}

# --- SECTION 1: LOG TODAY'S MEAL ---
st.subheader("🍽️ Log a Meal (Auto-Deduct Stock)")
with st.container(border=True):
    col_a, col_b, col_c, col_d = st.columns([2, 2, 1.5, 1.5])
    meal_type = col_a.selectbox("Meal", ["Breakfast", "Lunch", "Dinner"])
    dish_name = col_b.selectbox("Dish Prepared", list(RECIPES.keys()))
    people = col_c.number_input("No. of People", min_value=1, max_value=20, value=2, step=1)
    log_date = col_d.date_input("Date", value=date.today())

    ingredients = RECIPES[dish_name]["ingredients"]
    preview = ", ".join([f"{ing}: -{qty * people} {unit_map.get(ing, '')}" for ing, qty in ingredients.items()])
    st.caption(f"**Will deduct:** {preview}")

    if st.button("✅ Log Meal & Update Pantry", type="primary"):
        for ing, qty_per_person in ingredients.items():
            total_used = qty_per_person * people
            c.execute(
                "UPDATE items SET stock = MAX(0, stock - ?) WHERE name = ?",
                (total_used, ing)
            )
        c.execute(
            "INSERT INTO meal_logs (log_date, meal_type, dish_name, people) VALUES (?, ?, ?, ?)",
            (log_date.isoformat(), meal_type, dish_name, people)
        )
        conn.commit()
        st.success(f"Logged {meal_type}: {dish_name} for {people} people!")
        st.rerun()

# --- SECTION 2: SUGGESTED RECIPES & QUANTITY CALCULATOR ---
st.divider()
st.subheader("💡 Suggested Recipes (Based on Your Stock)")
calc_people = st.slider("Calculate ingredient quantities for how many people?", 1, 15, 2)

cols = st.columns(2)
for idx, (r_name, r_info) in enumerate(RECIPES.items()):
    r_ings = r_info["ingredients"]
    # Calculate max servings possible from current pantry stock
    max_servings = min(
        int(stock_map.get(ing, 0) // qty) for ing, qty in r_ings.items()
    )
    can_make = max_servings >= calc_people

    with cols[idx % 2]:
        with st.container(border=True):
            status_badge = "🟢 Ready to Cook" if can_make else "🔴 Need Restock"
            st.markdown(f"**{r_name}** — {status_badge}")
            st.caption(f"Best for: {r_info['meal']} • Max servings from current stock: **{max_servings} people**")

            # Show exact quantity needed for selected number of people
            for ing, qty in r_ings.items():
                needed = qty * calc_people
                have = stock_map.get(ing, 0)
                u = unit_map.get(ing, "")
                icon = "✅" if have >= needed else "⚠️"
                st.write(f"{icon} **{ing}:** need **{needed} {u}** (have {have:.0f} {u})")

# --- SIDEBAR: ADD NEW GROCERY ITEM ---
st.sidebar.header("➕ Add New Grocery Item")
with st.sidebar.form("add_form"):
    new_name = st.text_input("Item Name (e.g., Curd)")
    new_stock = st.number_input("Current Stock", min_value=1.0, value=1000.0)
    new_unit = st.selectbox("Unit", ["g", "ml", "pcs", "kg", "L"])
    new_threshold = st.number_input("Low Stock Alert At", min_value=0.0, value=250.0)
    if st.form_submit_button("Add to Pantry") and new_name:
        try:
            c.execute(
                "INSERT INTO items (name, stock, unit, low_threshold) VALUES (?, ?, ?, ?)",
                (new_name.strip(), new_stock, new_unit, new_threshold)
            )
            conn.commit()
            st.rerun()
        except sqlite3.IntegrityError:
            st.sidebar.error("Item already exists!")

# --- SECTION 3: CURRENT PANTRY INVENTORY ---
st.divider()
st.subheader("📦 Pantry Inventory")

for item_id, name, stock, unit, low_threshold in rows:
    is_low = stock <= low_threshold
    status = "🔴 Low Stock" if is_low else "🟢 In Stock"

    with st.container(border=True):
        c1, c2, c3 = st.columns([2.5, 2, 2.5])
        c1.markdown(f"### {name}")
        c1.caption(f"{status} • Alert below {low_threshold:.0f} {unit}")

        c2.metric("Remaining Stock", f"{stock:.0f} {unit}")

        with c3:
            if is_low:
                query = urllib.parse.quote(name)
                st.link_button("Order on Instamart", f"https://www.swiggy.com/instamart/search?query={query}")
                st.link_button("Order on BigBasket", f"https://www.bigbasket.com/ps/?q={query}")
            else:
                if st.button(f"+ Restock (+500 {unit})", key=f"restock_{item_id}"):
                    c.execute("UPDATE items SET stock = stock + 500 WHERE id = ?", (item_id,))
                    conn.commit()
                    st.rerun()

# --- SECTION 4: MEAL HISTORY LOG ---
st.divider()
st.subheader("📝 Recent Meals Logged")
logs = c.execute(
    "SELECT log_date, meal_type, dish_name, people FROM meal_logs ORDER BY id DESC LIMIT 10"
).fetchall()

if logs:
    for l_date, l_meal, l_dish, l_people in logs:
        st.write(f"• **{l_date}** — *{l_meal}*: **{l_dish}** for **{l_people}** people")
else:
    st.caption("No meals logged yet. Log your first meal above!")
