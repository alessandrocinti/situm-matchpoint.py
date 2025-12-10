import streamlit as st
import sqlite3, os
from uuid import uuid4
from math import radians, sin, cos, sqrt, atan2
from typing import List, Tuple
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import bcrypt, random

DB_PATH = "situm_pilot.db"

# ---------------- util ----------------
def rerun():
    if hasattr(st, "rerun"): st.rerun()
    else: st.experimental_rerun()

def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dlat/2)**2 + cos(radians(lat1))*cos(radians(lat2))*sin(dlon/2)**2
    return R * 2 * atan2(sqrt(a), sqrt(1-a))

def scholar_stub():
    return round(random.uniform(0.5, 1.0), 2)

# --------------- DB layer ---------------
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_conn(); cur = conn.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        uid TEXT PRIMARY KEY,
        role TEXT NOT NULL,           -- company / teacher / angel
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        pw_hash BLOB NOT NULL
    );
    CREATE TABLE IF NOT EXISTS companies(
        uid TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        gaps TEXT NOT NULL,           -- comma-separated
        lat REAL NOT NULL, lon REAL NOT NULL,
        radius INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS teachers(
        uid TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        skills TEXT NOT NULL,         -- comma-separated
        lat REAL NOT NULL, lon REAL NOT NULL,
        scholar REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS likes(
        from_uid TEXT NOT NULL,
        to_uid TEXT NOT NULL,
        UNIQUE(from_uid,to_uid)
    );
    CREATE TABLE IF NOT EXISTS matches(
        company_uid TEXT NOT NULL,
        teacher_uid TEXT NOT NULL,
        UNIQUE(company_uid, teacher_uid)
    );
    """)
    conn.commit()

    # seed demo if empty
    cur.execute("SELECT COUNT(*) c FROM users"); c = cur.fetchone()["c"]
    if c == 0:
        # teacher
        tid = uuid4().hex
        cur.execute("INSERT INTO users VALUES (?,?,?,?,?)",
            (tid,"teacher","Prof. Demo","teacher@demo.local", bcrypt.hashpw(b"pass", bcrypt.gensalt())))
        cur.execute("INSERT INTO teachers VALUES (?,?,?,?,?,?)",
            (tid,"Prof. Demo","python, ml",43.6,13.5,scholar_stub()))
        # company
        cid = uuid4().hex
        cur.execute("INSERT INTO users VALUES (?,?,?,?,?)",
            (cid,"company","ACME srl","company@demo.local", bcrypt.hashpw(b"pass", bcrypt.gensalt())))
        cur.execute("INSERT INTO companies VALUES (?,?,?,?,?,?)",
            (cid,"ACME srl","machine learning",43.6,13.4,80))
        # angel
        aid = uuid4().hex
        cur.execute("INSERT INTO users VALUES (?,?,?,?,?)",
            (aid,"angel","Angel Demo","angel@demo.local", bcrypt.hashpw(b"pass", bcrypt.gensalt())))
        conn.commit()
    conn.close()

def fetch_user_by_email(email):
    conn=get_conn(); row=conn.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone(); conn.close()
    return row

def fetch_user(uid):
    conn=get_conn(); row=conn.execute("SELECT * FROM users WHERE uid=?",(uid,)).fetchone(); conn.close()
    return row

def register_user(role,name,email,password):
    uid=uuid4().hex
    pw_hash=bcrypt.hashpw(password.encode(), bcrypt.gensalt())
    conn=get_conn()
    conn.execute("INSERT INTO users(uid,role,name,email,pw_hash) VALUES(?,?,?,?,?)",(uid,role,name,email,pw_hash))
    if role=="company":
        conn.execute("INSERT INTO companies(uid,name,gaps,lat,lon,radius) VALUES(?,?,?,?,?,?)",(uid,name,"",43.6,13.4,50))
    elif role=="teacher":
        conn.execute("INSERT INTO teachers(uid,name,skills,lat,lon,scholar) VALUES(?,?,?,?,?,?)",(uid,name,"",43.6,13.5,scholar_stub()))
    conn.commit(); conn.close()
    return uid

def update_company(uid,name,gaps,lat,lon,radius):
    conn=get_conn()
    conn.execute("UPDATE companies SET name=?,gaps=?,lat=?,lon=?,radius=? WHERE uid=?",
                 (name,gaps,lat,lon,radius,uid))
    conn.commit(); conn.close()

def update_teacher(uid,name,skills,lat,lon):
    conn=get_conn()
    conn.execute("UPDATE teachers SET name=?,skills=?,lat=?,lon=? WHERE uid=?",
                 (name,skills,lat,lon,uid))
    conn.commit(); conn.close()

def get_company(uid):
    conn=get_conn()
    u=conn.execute("SELECT * FROM users WHERE uid=?", (uid,)).fetchone()
    c=conn.execute("SELECT * FROM companies WHERE uid=?", (uid,)).fetchone()
    conn.close()
    return u,c

def get_teacher(uid):
    conn=get_conn()
    u=conn.execute("SELECT * FROM users WHERE uid=?", (uid,)).fetchone()
    t=conn.execute("SELECT * FROM teachers WHERE uid=?", (uid,)).fetchone()
    conn.close()
    return u,t

def list_teachers():
    conn=get_conn()
    rows=conn.execute("SELECT * FROM teachers").fetchall()
    conn.close()
    return rows

def list_company_likes_for_teacher(t_uid):
    conn=get_conn()
    rows=conn.execute("SELECT from_uid FROM likes WHERE to_uid=?", (t_uid,)).fetchall()
    conn.close()
    return [r["from_uid"] for r in rows]

def like(from_uid,to_uid):
    conn=get_conn()
    conn.execute("INSERT OR IGNORE INTO likes(from_uid,to_uid) VALUES(?,?)",(from_uid,to_uid))
    # if reciprocal like, create match
    r=conn.execute("SELECT 1 FROM likes WHERE from_uid=? AND to_uid=?",(to_uid,from_uid)).fetchone()
    if r:
        # decide which is company / teacher
        fr=fetch_user(from_uid); to=fetch_user(to_uid)
        comp_uid = from_uid if fr["role"]=="company" else to_uid
        teach_uid= from_uid if fr["role"]=="teacher" else to_uid
        conn.execute("INSERT OR IGNORE INTO matches(company_uid,teacher_uid) VALUES(?,?)",(comp_uid,teach_uid))
    conn.commit(); conn.close()

def user_matches(uid):
    conn=get_conn(); u=fetch_user(uid)
    out=[]
    if u["role"]=="company":
        rows=conn.execute("""SELECT m.teacher_uid t, t.name tname FROM matches m
                             JOIN teachers t ON t.uid=m.teacher_uid WHERE m.company_uid=?""",(uid,)).fetchall()
        out=[("teacher",r["t"],r["tname"]) for r in rows]
    elif u["role"]=="teacher":
        rows=conn.execute("""SELECT m.company_uid c, c2.name cname FROM matches m
                             JOIN companies c2 ON c2.uid=m.company_uid WHERE m.teacher_uid=?""",(uid,)).fetchall()
        out=[("company",r["c"],r["cname"]) for r in rows]
    else:
        rows=conn.execute("""SELECT m.company_uid c, c2.name cname, m.teacher_uid t, t2.name tname
                             FROM matches m
                             JOIN companies c2 ON c2.uid=m.company_uid
                             JOIN teachers t2 ON t2.uid=m.teacher_uid""").fetchall()
        out=[("pair",(r["c"],r["t"]), f'{r["cname"]} ⇄ {r["tname"]}') for r in rows]
    conn.close(); return out

def already_liked(from_uid,to_uid):
    conn=get_conn()
    r=conn.execute("SELECT 1 FROM likes WHERE from_uid=? AND to_uid=?",(from_uid,to_uid)).fetchone()
    conn.close()
    return r is not None

def match_exists(a,b):
    conn=get_conn()
    r=conn.execute("""SELECT 1 FROM matches WHERE (company_uid=? AND teacher_uid=?) 
                      OR (company_uid=? AND teacher_uid=?)""", (a,b,b,a)).fetchone()
    conn.close()
    return r is not None

# --------------- app state ---------------
st.set_page_config("SITUM MatchPoint", layout="centered")
if "uid" not in st.session_state: st.session_state.uid=None
if "role" not in st.session_state: st.session_state.role=None

# --------------- init ---------------
if not os.path.exists(DB_PATH): init_db()

# --------------- auth UI ---------------
st.title("📱 SITUM MatchPoint(SQLite + Login)")

tab_login, tab_signup = st.tabs(["Accedi", "Registrati"])

with tab_login:
    email = st.text_input("Email")
    pwd   = st.text_input("Password", type="password")
    if st.button("Accedi"):
        row = fetch_user_by_email(email)
        if not row:
            st.error("Utente non trovato.")
        else:
            ok = bcrypt.checkpw(pwd.encode(), row["pw_hash"])
            if not ok:
                st.error("Password errata.")
            else:
                st.session_state.uid=row["uid"]
                st.session_state.role=row["role"]
                st.success(f"Benvenuto, {row['name']} ({row['role']})")
                rerun()

with tab_signup:
    role = st.selectbox("Ruolo", ["company","teacher","angel"])
    name = st.text_input("Nome e cognome / Ragione sociale", key="s_name")
    email_s = st.text_input("Email istituzionale", key="s_email")
    pwd1 = st.text_input("Password", type="password", key="s_pw1")
    pwd2 = st.text_input("Ripeti password", type="password", key="s_pw2")
    if st.button("Crea account"):
        if not all([role,name,email_s,pwd1,pwd2]):
            st.error("Compila tutti i campi.")
        elif pwd1!=pwd2:
            st.error("Le password non coincidono.")
        elif fetch_user_by_email(email_s):
            st.error("Email già registrata.")
        else:
            uid=register_user(role,name,email_s,pwd1)
            st.success("Account creato. Accedi con le credenziali.")
            st.info(f"UID: {uid[:8]}")

st.divider()

if not st.session_state.uid:
    st.stop()

u = fetch_user(st.session_state.uid)

# --------------- pages ---------------
if u["role"]=="company":
    st.subheader("Profilo Impresa")
    urow, crow = get_company(u["uid"])
    name = st.text_input("Nome impresa", value=crow["name"])
    gaps = st.text_input("Skill gap (virgola)/Business Case", value=crow["gaps"])
    col1,col2,col3=st.columns(3)
    lat = col1.number_input("Lat", -90.0, 90.0, float(crow["lat"]), step=0.0001, format="%.4f")
    lon = col2.number_input("Lon", -180.0, 180.0, float(crow["lon"]), step=0.0001, format="%.4f")
    radius = col3.slider("Raggio (km)", 5, 200, int(crow["radius"]))
    if st.button("Salva profilo"):
        update_company(u["uid"],name,gaps,lat,lon,radius)
        st.success("Profilo aggiornato.")

    st.subheader("⚡ Swipe Docenti")
    # candidati
    teachers = list_teachers()
    if not teachers:
        st.info("Nessun docente in archivio.")
    else:
        # vettori
        corpus = [" ".join(t["skills"].split(",")) for t in teachers] + [" ".join(gaps.split(","))]
        vect = TfidfVectorizer().fit_transform(corpus); comp_vec = vect[-1]
        # ordina
        candidates=[]
        for idx,t in enumerate(teachers):
            if match_exists(u["uid"], t["uid"]) or already_liked(u["uid"], t["uid"]):
                continue
            dist = haversine_km(lat,lon,t["lat"],t["lon"])
            if dist>radius: continue
            sim = cosine_similarity(vect[idx], comp_vec)[0][0]
            score = 0.7*sim + 0.3*t["scholar"]
            candidates.append((score, dist, t))
        candidates.sort(reverse=True)

        if not candidates:
            st.info("Nessun docente da mostrare; allarga raggio o aggiorna gap.")
        else:
            score, dist, t = candidates[0]
            st.markdown(f"### {t['name']}  —  ⭐ {score:.2f} • 📍 {dist:.1f} km")
            st.caption(", ".join([s.strip() for s in t["skills"].split(",") if s.strip()]))
            b1,b2=st.columns(2)
            if b1.button("👍 Like"):
                like(u["uid"], t["uid"]); rerun()
            if b2.button("👎 Skip"):
                like(u["uid"], f"skip-{t['uid']}"); rerun()

    st.subheader("✅ Match confermati")
    for kind, other_uid, other_name in user_matches(u["uid"]):
        st.success(f"{crow['name']}  ⇄  {other_name}")

elif u["role"]=="teacher":
    st.subheader("Profilo Docente")
    urow, trow = get_teacher(u["uid"])
    name = st.text_input("Nome docente", value=trow["name"])
    skills = st.text_input("Competenze (virgola)", value=trow["skills"])
    col1,col2 = st.columns(2)
    lat = col1.number_input("Lat", -90.0, 90.0, float(trow["lat"]), step=0.0001, format="%.4f")
    lon = col2.number_input("Lon", -180.0, 180.0, float(trow["lon"]), step=0.0001, format="%.4f")
    if st.button("Salva profilo"):
        update_teacher(u["uid"],name,skills,lat,lon)
        st.success("Profilo aggiornato.")
    st.caption(f"Indice pubblicazioni (finto): {trow['scholar']}")

    st.subheader("Richieste dalle imprese")
    inbound = list_company_likes_for_teacher(u["uid"])
    if not inbound:
        st.info("Nessuna nuova richiesta.")
    else:
        conn=get_conn()
        for cid in inbound:
            row=conn.execute("SELECT name,gaps FROM companies WHERE uid=?", (cid,)).fetchone()
            if not row: continue
            st.markdown(f"**{row['name']}** — gap: {row['gaps']}")
            b1,b2=st.columns(2)
            if b1.button("👍 Accetta", key=f"a{cid}"):
                like(u["uid"], cid); rerun()
            if b2.button("👎 Rifiuta", key=f"r{cid}"):
                like(u["uid"], f"skip-{cid}"); rerun()
        conn.close()

    st.subheader("✅ Match confermati")
    for kind, other_uid, other_name in user_matches(u["uid"]):
        st.success(f"{name}  ⇄  {other_name}")

else:
    st.subheader("Match da presidiare (Angel)")
    pairs = user_matches(u["uid"])
    if not pairs:
        st.info("Nessun match presente.")
    else:
        for _, pair, label in pairs:
            st.write(f"📞 {label}  —  prepara proposta di slot")
