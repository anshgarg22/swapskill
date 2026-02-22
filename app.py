import streamlit as st
from supabase import create_client

# ==========================================
# 1. CONFIGURATION
# ==========================================

SUPABASE_URL = "******"
SUPABASE_KEY = "****************"


@st.cache_resource
def init_db():
    return create_client(SUPABASE_URL, SUPABASE_KEY)

supabase = init_db()

st.set_page_config(page_title="SkillSwap", page_icon="🤝", layout="centered")

# ==========================================
# 2. AUTHENTICATION
# ==========================================

if "session" not in st.session_state:
    st.session_state.session = None

# Restore session on refresh
if st.session_state.session:
    supabase.postgrest.auth(
        st.session_state.session.access_token
    )

def sign_up(email, password):
    try:
        res = supabase.auth.sign_up({
            "email": email,
            "password": password
        })
        return res.user, None
    except Exception as e:
        return None, str(e)

def sign_in(email, password):
    try:
        res = supabase.auth.sign_in_with_password({
            "email": email,
            "password": password
        })

        # IMPORTANT: Attach session token
        supabase.postgrest.auth(res.session.access_token)

        st.session_state.session = res.session
        return res.user, None
    except Exception as e:
        return None, str(e)

def sign_out():
    supabase.auth.sign_out()
    st.session_state.session = None

# Sidebar UI
st.sidebar.title("🔐 Account")

auth_mode = st.sidebar.radio("Choose Option", ["Login", "Sign Up"])
auth_email = st.sidebar.text_input("Email")
auth_password = st.sidebar.text_input("Password", type="password")

if st.sidebar.button(auth_mode):
    if auth_mode == "Sign Up":
        user, error = sign_up(auth_email, auth_password)
        if user:
            st.sidebar.success("Account created! Now login.")
        else:
            st.sidebar.error(error)

    elif auth_mode == "Login":
        user, error = sign_in(auth_email, auth_password)
        if user:
            st.sidebar.success("Logged in successfully!")
        else:
            st.sidebar.error(error)

if st.session_state.session:
    st.sidebar.success(
        f"Logged in as {st.session_state.session.user.email}"
    )
    if st.sidebar.button("Logout"):
        sign_out()
        st.rerun()

# Protect App
if not st.session_state.session:
    st.warning("Please login to use SkillSwap.")
    st.stop()

# ==========================================
# 3. DATABASE FUNCTIONS
# ==========================================

def get_skills_from_db():
    try:
        res = supabase.table("skill").select("*").execute()
        return res.data if res.data else []
    except Exception as e:
        st.error(f"Database Error: {e}")
        return []

def register_user(full_name, teach_ids, learn_ids):

    user_id = st.session_state.session.user.id
    email = st.session_state.session.user.email

    try:
        # Check if profile exists
        existing = supabase.table("users") \
            .select("*") \
            .eq("user_id", user_id) \
            .execute()

        if not existing.data:
            # Create profile first time
            supabase.table("users").insert({
                "user_id": user_id,
                "full_name": full_name,
                "email": email
            }).execute()
        else:
            # Optional: update name if changed
            supabase.table("users").update({
                "full_name": full_name
            }).eq("user_id", user_id).execute()

        # Get existing skills for this user
        existing_skills = supabase.table("user_skill") \
            .select("skill_id, type") \
            .eq("user_id", user_id) \
            .execute().data

        existing_set = {(s["skill_id"], s["type"]) for s in existing_skills}

        new_entries = []

        # Add new teach skills
        for s_id in teach_ids:
            if (s_id, "teach") not in existing_set:
                new_entries.append({
                    "user_id": user_id,
                    "skill_id": s_id,
                    "type": "teach"
                })

        # Add new learn skills
        for s_id in learn_ids:
            if (s_id, "learn") not in existing_set:
                new_entries.append({
                    "user_id": user_id,
                    "skill_id": s_id,
                    "type": "learn"
                })

        if new_entries:
            supabase.table("user_skill") \
                .insert(new_entries) \
                .execute()

        return True, user_id

    except Exception as e:
        return False, str(e)


def find_mutual_matches(current_user_id):

    matches = []

    # My skills
    my_rows = supabase.table("user_skill") \
        .select("skill_id, type") \
        .eq("user_id", current_user_id) \
        .execute().data

    if not my_rows:
        return []

    my_teach = {r["skill_id"] for r in my_rows if r["type"] == "teach"}
    my_learn = {r["skill_id"] for r in my_rows if r["type"] == "learn"}

    # Others' skills
    other_rows = supabase.table("user_skill") \
        .select("user_id, skill_id, type, users(full_name,email)") \
        .neq("user_id", current_user_id) \
        .execute().data

    partners = {}

    for row in other_rows:
        uid = row["user_id"]

        if uid not in partners:
            partners[uid] = {
                "teach": set(),
                "learn": set(),
                "info": row["users"]
            }

        if row["type"] == "teach":
            partners[uid]["teach"].add(row["skill_id"])
        else:
            partners[uid]["learn"].add(row["skill_id"])

    for uid, data in partners.items():

        mutual_1 = data["teach"].intersection(my_learn)
        mutual_2 = data["learn"].intersection(my_teach)

        if mutual_1 and mutual_2:

            skill_get_id = list(mutual_1)[0]
            skill_give_id = list(mutual_2)[0]

            skill_get = supabase.table("skill") \
                .select("name") \
                .eq("skill_id", skill_get_id) \
                .single() \
                .execute().data["name"]

            skill_give = supabase.table("skill") \
                .select("name") \
                .eq("skill_id", skill_give_id) \
                .single() \
                .execute().data["name"]

            matches.append({
                "name": data["info"]["full_name"],
                "email": data["info"]["email"],
                "they_teach": skill_get,
                "they_want": skill_give
            })

    return matches

# ==========================================
# 4. FRONTEND
# ==========================================

st.title("🤝 SkillSwap")
st.markdown("### Find your perfect learning partner.")

all_skills = get_skills_from_db()

if not all_skills:
    st.warning("No skills found in database.")
    st.stop()

skill_map = {
    f"{s['name']} ({s['category']})": s["skill_id"]
    for s in all_skills
}

with st.container(border=True):

    st.subheader("Create Profile")

    full_name = st.text_input("Full Name")

    st.divider()

    teach_names = st.multiselect(
        "Skills you can TEACH:",
        options=list(skill_map.keys())
    )

    available_learn = [
        s for s in skill_map.keys()
        if s not in teach_names
    ]

    learn_names = st.multiselect(
        "Skills you want to LEARN:",
        options=available_learn
    )

    submitted = st.button(
        "Register & Find Matches 🚀",
        type="primary",
        use_container_width=True
    )

if submitted:

    if not full_name or not teach_names or not learn_names:
        st.error("All fields required.")
    else:

        teach_ids = [skill_map[n] for n in teach_names]
        learn_ids = [skill_map[n] for n in learn_names]

        success, result = register_user(
            full_name,
            teach_ids,
            learn_ids
        )

        if success:

            st.success("Profile Created Successfully!")

            matches = find_mutual_matches(result)

            st.divider()
            st.subheader(
                f"🎉 We found {len(matches)} Mutual Matches!"
            )

            if matches:
                for m in matches:
                    with st.expander(f"Match: {m['name']}"):
                        st.markdown(f"""
                        🎓 **They teach:** {m['they_teach']}  
                        🏫 **You teach:** {m['they_want']}  
                        📧 **Email:** {m['email']}
                        """)
            else:
                st.info("No mutual matches found.")

        else:
            st.error(result)

