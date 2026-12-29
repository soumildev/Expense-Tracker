import base64
import json
import math
import os
import re
import urllib.error
import urllib.request
import uuid
from collections import Counter
from datetime import date, timedelta

from flask import Flask, abort, g, redirect, render_template_string, request, send_from_directory, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("DATA_DIR") or os.path.join(BASE, "data")
CATEGORIES = ["Food", "Travel", "Shopping", "Home", "Other"]
ALLOWED = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf"}

def secret_key():
    """Keep the same key between restarts so people stay logged in."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    os.makedirs(DATA, exist_ok=True)
    path = os.path.join(DATA, "secret_key.txt")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(uuid.uuid4().hex + uuid.uuid4().hex)
    with open(path) as f:
        return f.read()


app = Flask(__name__)
app.secret_key = secret_key()
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


def users_file():
    return os.path.join(DATA, "users.json")


def load_users():
    if os.path.exists(users_file()):
        with open(users_file()) as f:
            return json.load(f)
    return {}


def user_path(name):
    """Every account has its own folder."""
    return os.path.join(DATA, g.user, name)


def adopt_old_files(folder):
    """The first account takes over data saved before logins existed."""
    for name in ("expenses.json", "expenses_v2.json", "bills", "gemini_key.txt"):
        old = os.path.join(BASE, name)
        if os.path.exists(old):
            os.rename(old, os.path.join(folder, name))


@app.before_request
def require_login():
    if request.endpoint in ("signup", "login"):
        return None
    user = load_users().get(session.get("user", ""))
    if not user:
        return redirect(url_for("login"))
    g.user = user["id"]
    return None


@app.route("/signup", methods=["GET", "POST"])
def signup():
    error = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        users = load_users()
        if "@" not in email or len(password) < 6:
            error = "Enter an email and a password of at least 6 characters."
        elif email in users:
            error = "That email already has an account. Log in instead."
        else:
            uid = uuid.uuid4().hex
            folder = os.path.join(DATA, uid)
            os.makedirs(folder, exist_ok=True)
            if not users:
                adopt_old_files(folder)
            users[email] = {"id": uid, "password": generate_password_hash(password, method="pbkdf2:sha256")}
            with open(users_file(), "w") as f:
                json.dump(users, f, indent=1)
            session["user"] = email
            return redirect("/")
    return render_template_string(AUTH_PAGE, title="Sign up", error=error,
                                  other="/login", other_text="I already have an account")


@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = load_users().get(email)
        if user and check_password_hash(user["password"], request.form.get("password", "")):
            session["user"] = email
            return redirect("/")
        error = "Wrong email or password."
    return render_template_string(AUTH_PAGE, title="Log in", error=error,
                                  other="/signup", other_text="Create an account")


@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect("/login")


def save(data):
    path = user_path("expenses_v2.json")
    with open(path + ".tmp", "w") as f:
        json.dump(data, f, indent=1)
    os.replace(path + ".tmp", path)


def load():
    path = user_path("expenses_v2.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    data = []
    old = user_path("expenses.json")
    if os.path.exists(old):  # copy old entries once
        with open(old) as f:
            for item, amount in json.load(f):
                data.append({"id": uuid.uuid4().hex, "item": item, "amount": amount,
                             "date": date.today().isoformat(), "category": "Other", "bill": ""})
        save(data)
    return data


def money(value):
    """A positive, real number; anything else raises ValueError."""
    amount = float(value)
    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("bad amount")
    return amount


def read_form(entry):
    entry["item"] = request.form.get("item", "").strip()
    try:
        entry["amount"] = money(request.form.get("amount", ""))
        entry["date"] = date.fromisoformat(request.form.get("date", "")).isoformat()
    except ValueError:
        abort(400, "Check the amount and date.")
    category = request.form.get("category")
    entry["category"] = category if category in CATEGORIES else "Other"

    bill = request.files.get("bill")
    if bill and bill.filename:
        ext = os.path.splitext(bill.filename)[1].lower()
        if ext not in ALLOWED:
            abort(400, "Only photos or PDF files.")
        os.makedirs(user_path("bills"), exist_ok=True)
        name = uuid.uuid4().hex + ext
        bill.save(os.path.join(user_path("bills"), name))
        remove_bill(entry)
        entry["bill"] = name


def remove_bill(entry):
    if entry.get("bill"):
        path = os.path.join(user_path("bills"), entry["bill"])
        if os.path.exists(path):
            os.remove(path)


def icon(d):
    return ('<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + d + '"/></svg>')


ICONS = {
    "user": icon("M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM5 21v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2"),
    "home": icon("M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"),
    "bills": icon("M6 3h12v18l-6-4-6 4z"),
    "search": icon("M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4"),
    "bell": icon("M6 16V10a6 6 0 0 1 12 0v6l2 2H4zM10 21h4"),
    "info": icon("M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 8h.01"),
    "logout": icon("M9 4H5v16h4M15 8l4 4-4 4M19 12H9"),
    "pdf": icon("M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6"),
    "photo": icon("M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M7 10h2l1-2h4l1 2h2v6H7zM12 14.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z"),
    "calendar": icon("M5 5h14v15H5zM5 10h14M9 3v4M15 3v4"),
}

NAV = """<nav class="nav">""" + "".join(
    '<a href="%s" aria-label="%s" class="{{ \'on\' if request.path == \'%s\' }}">%s</a>' % (url, name, url, ICONS[key])
    for url, name, key in (("/", "Home", "home"), ("/bills", "Saved bills", "bills"), ("/search", "Search", "search"),
                           ("/alerts", "Alerts", "bell"), ("/account", "Account", "user"))) + "</nav>"

NAV_STYLE = """<style>
body{padding-bottom:96px}
.nav{position:fixed;left:0;right:0;bottom:0;display:flex;justify-content:space-around;padding:14px 8px 18px;
background:var(--bg);border-top:1px solid var(--line);z-index:5}
.nav a{color:var(--muted);padding:6px 12px}.nav a.on{color:var(--accent)}
</style>"""

THEME = """
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#fbfaf7;--card:#fff;--text:#17161a;--muted:#77747d;--line:#e6e3dc;--accent:#d62839;
--h0:#eeecea;--h1:#f9d5dc;--h2:#f19aaa;--h3:#e5596c;--h4:#c4162c}
.dark{--bg:#0e0d11;--card:#19181e;--text:#f3f1f6;--muted:#97939f;--line:#2b2933;--accent:#8b6cf6;
--h0:#2b2a40;--h1:#2e2650;--h2:#4f3c99;--h3:#8361ea;--h4:#cbbcff}
*{box-sizing:border-box}
body:before{content:'';position:fixed;inset:0 0 0 -400px;z-index:-1;pointer-events:none;background:var(--accent);
opacity:.22;-webkit-mask:url("data:image/svg+xml,%3Csvg%20xmlns%3D%27http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%27%20width%3D%27400%27%20height%3D%27400%27%3E%3Cpath%20d%3D%27M0%20-102.8%20L8%20-103.4%20L16%20-103.2%20L24%20-102.4%20L32%20-101.1%20L40%20-99.4%20L48%20-97.5%20L56%20-95.4%20L64%20-93.3%20L72%20-91.2%20L80%20-88.8%20L88%20-86.2%20L96%20-83.2%20L104%20-79.6%20L112%20-75.3%20L120%20-70.4%20L128%20-65.0%20L136%20-59.1%20L144%20-53.3%20L152%20-47.7%20L160%20-42.9%20L168%20-39.3%20L176%20-37.2%20L184%20-36.9%20L192%20-38.5%20L200%20-41.9%20L208%20-47.1%20L216%20-53.5%20L224%20-60.8%20L232%20-68.5%20L240%20-75.9%20L248%20-82.6%20L256%20-88.1%20L264%20-92.2%20L272%20-94.8%20L280%20-95.9%20L288%20-95.7%20L296%20-94.6%20L304%20-92.9%20L312%20-91.1%20L320%20-89.6%20L328%20-88.6%20L336%20-88.3%20L344%20-88.9%20L352%20-90.3%20L360%20-92.4%20L368%20-94.8%20L376%20-97.3%20L384%20-99.6%20L392%20-101.5%20L400%20-102.8M0%20-46.4%20L8%20-41.0%20L16%20-36.0%20L24%20-31.8%20L32%20-28.6%20L40%20-26.7%20L48%20-26.0%20L56%20-26.5%20L64%20-28.0%20L72%20-30.1%20L80%20-32.4%20L88%20-34.4%20L96%20-35.8%20L104%20-36.2%20L112%20-35.4%20L120%20-33.3%20L128%20-30.1%20L136%20-25.8%20L144%20-21.1%20L152%20-16.2%20L160%20-11.7%20L168%20-8.2%20L176%20-5.9%20L184%20-5.2%20L192%20-6.2%20L200%20-8.8%20L208%20-13.0%20L216%20-18.4%20L224%20-24.7%20L232%20-31.3%20L240%20-38.1%20L248%20-44.5%20L256%20-50.3%20L264%20-55.3%20L272%20-59.5%20L280%20-62.9%20L288%20-65.6%20L296%20-67.7%20L304%20-69.3%20L312%20-70.5%20L320%20-71.4%20L328%20-71.9%20L336%20-72.0%20L344%20-71.5%20L352%20-70.3%20L360%20-68.3%20L368%20-65.4%20L376%20-61.6%20L384%20-57.0%20L392%20-51.9%20L400%20-46.4M0%200.0%20L8%208.7%20L16%2016.8%20L24%2023.9%20L32%2029.5%20L40%2033.4%20L48%2035.4%20L56%2035.7%20L64%2034.5%20L72%2032.1%20L80%2028.8%20L88%2025.3%20L96%2021.7%20L104%2018.4%20L112%2015.7%20L120%2013.6%20L128%2012.0%20L136%2010.9%20L144%2010.2%20L152%209.4%20L160%208.6%20L168%207.5%20L176%206.1%20L184%204.3%20L192%202.2%20L200%200.0%20L208%20-2.2%20L216%20-4.3%20L224%20-6.1%20L232%20-7.5%20L240%20-8.6%20L248%20-9.4%20L256%20-10.2%20L264%20-10.9%20L272%20-12.0%20L280%20-13.6%20L288%20-15.7%20L296%20-18.4%20L304%20-21.7%20L312%20-25.3%20L320%20-28.8%20L328%20-32.1%20L336%20-34.5%20L344%20-35.7%20L352%20-35.4%20L360%20-33.4%20L368%20-29.5%20L376%20-23.9%20L384%20-16.8%20L392%20-8.7%20L400%20-0.0M0%2046.4%20L8%2051.9%20L16%2057.0%20L24%2061.6%20L32%2065.4%20L40%2068.3%20L48%2070.3%20L56%2071.5%20L64%2072.0%20L72%2071.9%20L80%2071.4%20L88%2070.5%20L96%2069.3%20L104%2067.7%20L112%2065.6%20L120%2062.9%20L128%2059.5%20L136%2055.3%20L144%2050.3%20L152%2044.5%20L160%2038.1%20L168%2031.3%20L176%2024.7%20L184%2018.4%20L192%2013.0%20L200%208.8%20L208%206.2%20L216%205.2%20L224%205.9%20L232%208.2%20L240%2011.7%20L248%2016.2%20L256%2021.1%20L264%2025.8%20L272%2030.1%20L280%2033.3%20L288%2035.4%20L296%2036.2%20L304%2035.8%20L312%2034.4%20L320%2032.4%20L328%2030.1%20L336%2028.0%20L344%2026.5%20L352%2026.0%20L360%2026.7%20L368%2028.6%20L376%2031.8%20L384%2036.0%20L392%2041.0%20L400%2046.4M0%20102.8%20L8%20101.5%20L16%2099.6%20L24%2097.3%20L32%2094.8%20L40%2092.4%20L48%2090.3%20L56%2088.9%20L64%2088.3%20L72%2088.6%20L80%2089.6%20L88%2091.1%20L96%2092.9%20L104%2094.6%20L112%2095.7%20L120%2095.9%20L128%2094.8%20L136%2092.2%20L144%2088.1%20L152%2082.6%20L160%2075.9%20L168%2068.5%20L176%2060.8%20L184%2053.5%20L192%2047.1%20L200%2041.9%20L208%2038.5%20L216%2036.9%20L224%2037.2%20L232%2039.3%20L240%2042.9%20L248%2047.7%20L256%2053.3%20L264%2059.1%20L272%2065.0%20L280%2070.4%20L288%2075.3%20L296%2079.6%20L304%2083.2%20L312%2086.2%20L320%2088.8%20L328%2091.2%20L336%2093.3%20L344%2095.4%20L352%2097.5%20L360%2099.4%20L368%20101.1%20L376%20102.4%20L384%20103.2%20L392%20103.4%20L400%20102.8M0%20158.1%20L8%20152.9%20L16%20146.5%20L24%20139.2%20L32%20131.5%20L40%20124.1%20L48%20117.4%20L56%20111.9%20L64%20107.8%20L72%20105.2%20L80%20104.1%20L88%20104.3%20L96%20105.4%20L104%20107.1%20L112%20108.9%20L120%20110.4%20L128%20111.4%20L136%20111.7%20L144%20111.1%20L152%20109.7%20L160%20107.6%20L168%20105.2%20L176%20102.7%20L184%20100.4%20L192%2098.5%20L200%2097.2%20L208%2096.6%20L216%2096.8%20L224%2097.6%20L232%2098.9%20L240%20100.6%20L248%20102.5%20L256%20104.6%20L264%20106.7%20L272%20108.8%20L280%20111.2%20L288%20113.8%20L296%20116.8%20L304%20120.4%20L312%20124.7%20L320%20129.6%20L328%20135.0%20L336%20140.9%20L344%20146.7%20L352%20152.3%20L360%20157.1%20L368%20160.7%20L376%20162.8%20L384%20163.1%20L392%20161.5%20L400%20158.1M0%20191.2%20L8%20187.0%20L16%20181.6%20L24%20175.3%20L32%20168.7%20L40%20161.9%20L48%20155.5%20L56%20149.7%20L64%20144.7%20L72%20140.5%20L80%20137.1%20L88%20134.4%20L96%20132.3%20L104%20130.7%20L112%20129.5%20L120%20128.6%20L128%20128.1%20L136%20128.0%20L144%20128.5%20L152%20129.7%20L160%20131.7%20L168%20134.6%20L176%20138.4%20L184%20143.0%20L192%20148.1%20L200%20153.6%20L208%20159.0%20L216%20164.0%20L224%20168.2%20L232%20171.4%20L240%20173.3%20L248%20174.0%20L256%20173.5%20L264%20172.0%20L272%20169.9%20L280%20167.6%20L288%20165.6%20L296%20164.2%20L304%20163.8%20L312%20164.6%20L320%20166.7%20L328%20169.9%20L336%20174.2%20L344%20178.9%20L352%20183.8%20L360%20188.3%20L368%20191.8%20L376%20194.1%20L384%20194.8%20L392%20193.8%20L400%20191.2M0%20200.0%20L8%20197.8%20L16%20195.7%20L24%20193.9%20L32%20192.5%20L40%20191.4%20L48%20190.6%20L56%20189.8%20L64%20189.1%20L72%20188.0%20L80%20186.4%20L88%20184.3%20L96%20181.6%20L104%20178.3%20L112%20174.7%20L120%20171.2%20L128%20167.9%20L136%20165.5%20L144%20164.3%20L152%20164.6%20L160%20166.6%20L168%20170.5%20L176%20176.1%20L184%20183.2%20L192%20191.3%20L200%20200.0%20L208%20208.7%20L216%20216.8%20L224%20223.9%20L232%20229.5%20L240%20233.4%20L248%20235.4%20L256%20235.7%20L264%20234.5%20L272%20232.1%20L280%20228.8%20L288%20225.3%20L296%20221.7%20L304%20218.4%20L312%20215.7%20L320%20213.6%20L328%20212.0%20L336%20210.9%20L344%20210.2%20L352%20209.4%20L360%20208.6%20L368%20207.5%20L376%20206.1%20L384%20204.3%20L392%20202.2%20L400%20200.0M0%20208.8%20L8%20206.2%20L16%20205.2%20L24%20205.9%20L32%20208.2%20L40%20211.7%20L48%20216.2%20L56%20221.1%20L64%20225.8%20L72%20230.1%20L80%20233.3%20L88%20235.4%20L96%20236.2%20L104%20235.8%20L112%20234.4%20L120%20232.4%20L128%20230.1%20L136%20228.0%20L144%20226.5%20L152%20226.0%20L160%20226.7%20L168%20228.6%20L176%20231.8%20L184%20236.0%20L192%20241.0%20L200%20246.4%20L208%20251.9%20L216%20257.0%20L224%20261.6%20L232%20265.4%20L240%20268.3%20L248%20270.3%20L256%20271.5%20L264%20272.0%20L272%20271.9%20L280%20271.4%20L288%20270.5%20L296%20269.3%20L304%20267.7%20L312%20265.6%20L320%20262.9%20L328%20259.5%20L336%20255.3%20L344%20250.3%20L352%20244.5%20L360%20238.1%20L368%20231.3%20L376%20224.7%20L384%20218.4%20L392%20213.0%20L400%20208.8M0%20241.9%20L8%20238.5%20L16%20236.9%20L24%20237.2%20L32%20239.3%20L40%20242.9%20L48%20247.7%20L56%20253.3%20L64%20259.1%20L72%20265.0%20L80%20270.4%20L88%20275.3%20L96%20279.6%20L104%20283.2%20L112%20286.2%20L120%20288.8%20L128%20291.2%20L136%20293.3%20L144%20295.4%20L152%20297.5%20L160%20299.4%20L168%20301.1%20L176%20302.4%20L184%20303.2%20L192%20303.4%20L200%20302.8%20L208%20301.5%20L216%20299.6%20L224%20297.3%20L232%20294.8%20L240%20292.4%20L248%20290.3%20L256%20288.9%20L264%20288.3%20L272%20288.6%20L280%20289.6%20L288%20291.1%20L296%20292.9%20L304%20294.6%20L312%20295.7%20L320%20295.9%20L328%20294.8%20L336%20292.2%20L344%20288.1%20L352%20282.6%20L360%20275.9%20L368%20268.5%20L376%20260.8%20L384%20253.5%20L392%20247.1%20L400%20241.9M0%20297.2%20L8%20296.6%20L16%20296.8%20L24%20297.6%20L32%20298.9%20L40%20300.6%20L48%20302.5%20L56%20304.6%20L64%20306.7%20L72%20308.8%20L80%20311.2%20L88%20313.8%20L96%20316.8%20L104%20320.4%20L112%20324.7%20L120%20329.6%20L128%20335.0%20L136%20340.9%20L144%20346.7%20L152%20352.3%20L160%20357.1%20L168%20360.7%20L176%20362.8%20L184%20363.1%20L192%20361.5%20L200%20358.1%20L208%20352.9%20L216%20346.5%20L224%20339.2%20L232%20331.5%20L240%20324.1%20L248%20317.4%20L256%20311.9%20L264%20307.8%20L272%20305.2%20L280%20304.1%20L288%20304.3%20L296%20305.4%20L304%20307.1%20L312%20308.9%20L320%20310.4%20L328%20311.4%20L336%20311.7%20L344%20311.1%20L352%20309.7%20L360%20307.6%20L368%20305.2%20L376%20302.7%20L384%20300.4%20L392%20298.5%20L400%20297.2M0%20353.6%20L8%20359.0%20L16%20364.0%20L24%20368.2%20L32%20371.4%20L40%20373.3%20L48%20374.0%20L56%20373.5%20L64%20372.0%20L72%20369.9%20L80%20367.6%20L88%20365.6%20L96%20364.2%20L104%20363.8%20L112%20364.6%20L120%20366.7%20L128%20369.9%20L136%20374.2%20L144%20378.9%20L152%20383.8%20L160%20388.3%20L168%20391.8%20L176%20394.1%20L184%20394.8%20L192%20393.8%20L200%20391.2%20L208%20387.0%20L216%20381.6%20L224%20375.3%20L232%20368.7%20L240%20361.9%20L248%20355.5%20L256%20349.7%20L264%20344.7%20L272%20340.5%20L280%20337.1%20L288%20334.4%20L296%20332.3%20L304%20330.7%20L312%20329.5%20L320%20328.6%20L328%20328.1%20L336%20328.0%20L344%20328.5%20L352%20329.7%20L360%20331.7%20L368%20334.6%20L376%20338.4%20L384%20343.0%20L392%20348.1%20L400%20353.6M0%20400.0%20L8%20408.7%20L16%20416.8%20L24%20423.9%20L32%20429.5%20L40%20433.4%20L48%20435.4%20L56%20435.7%20L64%20434.5%20L72%20432.1%20L80%20428.8%20L88%20425.3%20L96%20421.7%20L104%20418.4%20L112%20415.7%20L120%20413.6%20L128%20412.0%20L136%20410.9%20L144%20410.2%20L152%20409.4%20L160%20408.6%20L168%20407.5%20L176%20406.1%20L184%20404.3%20L192%20402.2%20L200%20400.0%20L208%20397.8%20L216%20395.7%20L224%20393.9%20L232%20392.5%20L240%20391.4%20L248%20390.6%20L256%20389.8%20L264%20389.1%20L272%20388.0%20L280%20386.4%20L288%20384.3%20L296%20381.6%20L304%20378.3%20L312%20374.7%20L320%20371.2%20L328%20367.9%20L336%20365.5%20L344%20364.3%20L352%20364.6%20L360%20366.6%20L368%20370.5%20L376%20376.1%20L384%20383.2%20L392%20391.3%20L400%20400.0M0%20446.4%20L8%20451.9%20L16%20457.0%20L24%20461.6%20L32%20465.4%20L40%20468.3%20L48%20470.3%20L56%20471.5%20L64%20472.0%20L72%20471.9%20L80%20471.4%20L88%20470.5%20L96%20469.3%20L104%20467.7%20L112%20465.6%20L120%20462.9%20L128%20459.5%20L136%20455.3%20L144%20450.3%20L152%20444.5%20L160%20438.1%20L168%20431.3%20L176%20424.7%20L184%20418.4%20L192%20413.0%20L200%20408.8%20L208%20406.2%20L216%20405.2%20L224%20405.9%20L232%20408.2%20L240%20411.7%20L248%20416.2%20L256%20421.1%20L264%20425.8%20L272%20430.1%20L280%20433.3%20L288%20435.4%20L296%20436.2%20L304%20435.8%20L312%20434.4%20L320%20432.4%20L328%20430.1%20L336%20428.0%20L344%20426.5%20L352%20426.0%20L360%20426.7%20L368%20428.6%20L376%20431.8%20L384%20436.0%20L392%20441.0%20L400%20446.4M0%20502.8%20L8%20501.5%20L16%20499.6%20L24%20497.3%20L32%20494.8%20L40%20492.4%20L48%20490.3%20L56%20488.9%20L64%20488.3%20L72%20488.6%20L80%20489.6%20L88%20491.1%20L96%20492.9%20L104%20494.6%20L112%20495.7%20L120%20495.9%20L128%20494.8%20L136%20492.2%20L144%20488.1%20L152%20482.6%20L160%20475.9%20L168%20468.5%20L176%20460.8%20L184%20453.5%20L192%20447.1%20L200%20441.9%20L208%20438.5%20L216%20436.9%20L224%20437.2%20L232%20439.3%20L240%20442.9%20L248%20447.7%20L256%20453.3%20L264%20459.1%20L272%20465.0%20L280%20470.4%20L288%20475.3%20L296%20479.6%20L304%20483.2%20L312%20486.2%20L320%20488.8%20L328%20491.2%20L336%20493.3%20L344%20495.4%20L352%20497.5%20L360%20499.4%20L368%20501.1%20L376%20502.4%20L384%20503.2%20L392%20503.4%20L400%20502.8%27%20fill%3D%27none%27%20stroke%3D%27black%27%20stroke-width%3D%271.5%27%2F%3E%3C%2Fsvg%3E") 0 0/400px 400px;mask:url("data:image/svg+xml,%3Csvg%20xmlns%3D%27http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%27%20width%3D%27400%27%20height%3D%27400%27%3E%3Cpath%20d%3D%27M0%20-102.8%20L8%20-103.4%20L16%20-103.2%20L24%20-102.4%20L32%20-101.1%20L40%20-99.4%20L48%20-97.5%20L56%20-95.4%20L64%20-93.3%20L72%20-91.2%20L80%20-88.8%20L88%20-86.2%20L96%20-83.2%20L104%20-79.6%20L112%20-75.3%20L120%20-70.4%20L128%20-65.0%20L136%20-59.1%20L144%20-53.3%20L152%20-47.7%20L160%20-42.9%20L168%20-39.3%20L176%20-37.2%20L184%20-36.9%20L192%20-38.5%20L200%20-41.9%20L208%20-47.1%20L216%20-53.5%20L224%20-60.8%20L232%20-68.5%20L240%20-75.9%20L248%20-82.6%20L256%20-88.1%20L264%20-92.2%20L272%20-94.8%20L280%20-95.9%20L288%20-95.7%20L296%20-94.6%20L304%20-92.9%20L312%20-91.1%20L320%20-89.6%20L328%20-88.6%20L336%20-88.3%20L344%20-88.9%20L352%20-90.3%20L360%20-92.4%20L368%20-94.8%20L376%20-97.3%20L384%20-99.6%20L392%20-101.5%20L400%20-102.8M0%20-46.4%20L8%20-41.0%20L16%20-36.0%20L24%20-31.8%20L32%20-28.6%20L40%20-26.7%20L48%20-26.0%20L56%20-26.5%20L64%20-28.0%20L72%20-30.1%20L80%20-32.4%20L88%20-34.4%20L96%20-35.8%20L104%20-36.2%20L112%20-35.4%20L120%20-33.3%20L128%20-30.1%20L136%20-25.8%20L144%20-21.1%20L152%20-16.2%20L160%20-11.7%20L168%20-8.2%20L176%20-5.9%20L184%20-5.2%20L192%20-6.2%20L200%20-8.8%20L208%20-13.0%20L216%20-18.4%20L224%20-24.7%20L232%20-31.3%20L240%20-38.1%20L248%20-44.5%20L256%20-50.3%20L264%20-55.3%20L272%20-59.5%20L280%20-62.9%20L288%20-65.6%20L296%20-67.7%20L304%20-69.3%20L312%20-70.5%20L320%20-71.4%20L328%20-71.9%20L336%20-72.0%20L344%20-71.5%20L352%20-70.3%20L360%20-68.3%20L368%20-65.4%20L376%20-61.6%20L384%20-57.0%20L392%20-51.9%20L400%20-46.4M0%200.0%20L8%208.7%20L16%2016.8%20L24%2023.9%20L32%2029.5%20L40%2033.4%20L48%2035.4%20L56%2035.7%20L64%2034.5%20L72%2032.1%20L80%2028.8%20L88%2025.3%20L96%2021.7%20L104%2018.4%20L112%2015.7%20L120%2013.6%20L128%2012.0%20L136%2010.9%20L144%2010.2%20L152%209.4%20L160%208.6%20L168%207.5%20L176%206.1%20L184%204.3%20L192%202.2%20L200%200.0%20L208%20-2.2%20L216%20-4.3%20L224%20-6.1%20L232%20-7.5%20L240%20-8.6%20L248%20-9.4%20L256%20-10.2%20L264%20-10.9%20L272%20-12.0%20L280%20-13.6%20L288%20-15.7%20L296%20-18.4%20L304%20-21.7%20L312%20-25.3%20L320%20-28.8%20L328%20-32.1%20L336%20-34.5%20L344%20-35.7%20L352%20-35.4%20L360%20-33.4%20L368%20-29.5%20L376%20-23.9%20L384%20-16.8%20L392%20-8.7%20L400%20-0.0M0%2046.4%20L8%2051.9%20L16%2057.0%20L24%2061.6%20L32%2065.4%20L40%2068.3%20L48%2070.3%20L56%2071.5%20L64%2072.0%20L72%2071.9%20L80%2071.4%20L88%2070.5%20L96%2069.3%20L104%2067.7%20L112%2065.6%20L120%2062.9%20L128%2059.5%20L136%2055.3%20L144%2050.3%20L152%2044.5%20L160%2038.1%20L168%2031.3%20L176%2024.7%20L184%2018.4%20L192%2013.0%20L200%208.8%20L208%206.2%20L216%205.2%20L224%205.9%20L232%208.2%20L240%2011.7%20L248%2016.2%20L256%2021.1%20L264%2025.8%20L272%2030.1%20L280%2033.3%20L288%2035.4%20L296%2036.2%20L304%2035.8%20L312%2034.4%20L320%2032.4%20L328%2030.1%20L336%2028.0%20L344%2026.5%20L352%2026.0%20L360%2026.7%20L368%2028.6%20L376%2031.8%20L384%2036.0%20L392%2041.0%20L400%2046.4M0%20102.8%20L8%20101.5%20L16%2099.6%20L24%2097.3%20L32%2094.8%20L40%2092.4%20L48%2090.3%20L56%2088.9%20L64%2088.3%20L72%2088.6%20L80%2089.6%20L88%2091.1%20L96%2092.9%20L104%2094.6%20L112%2095.7%20L120%2095.9%20L128%2094.8%20L136%2092.2%20L144%2088.1%20L152%2082.6%20L160%2075.9%20L168%2068.5%20L176%2060.8%20L184%2053.5%20L192%2047.1%20L200%2041.9%20L208%2038.5%20L216%2036.9%20L224%2037.2%20L232%2039.3%20L240%2042.9%20L248%2047.7%20L256%2053.3%20L264%2059.1%20L272%2065.0%20L280%2070.4%20L288%2075.3%20L296%2079.6%20L304%2083.2%20L312%2086.2%20L320%2088.8%20L328%2091.2%20L336%2093.3%20L344%2095.4%20L352%2097.5%20L360%2099.4%20L368%20101.1%20L376%20102.4%20L384%20103.2%20L392%20103.4%20L400%20102.8M0%20158.1%20L8%20152.9%20L16%20146.5%20L24%20139.2%20L32%20131.5%20L40%20124.1%20L48%20117.4%20L56%20111.9%20L64%20107.8%20L72%20105.2%20L80%20104.1%20L88%20104.3%20L96%20105.4%20L104%20107.1%20L112%20108.9%20L120%20110.4%20L128%20111.4%20L136%20111.7%20L144%20111.1%20L152%20109.7%20L160%20107.6%20L168%20105.2%20L176%20102.7%20L184%20100.4%20L192%2098.5%20L200%2097.2%20L208%2096.6%20L216%2096.8%20L224%2097.6%20L232%2098.9%20L240%20100.6%20L248%20102.5%20L256%20104.6%20L264%20106.7%20L272%20108.8%20L280%20111.2%20L288%20113.8%20L296%20116.8%20L304%20120.4%20L312%20124.7%20L320%20129.6%20L328%20135.0%20L336%20140.9%20L344%20146.7%20L352%20152.3%20L360%20157.1%20L368%20160.7%20L376%20162.8%20L384%20163.1%20L392%20161.5%20L400%20158.1M0%20191.2%20L8%20187.0%20L16%20181.6%20L24%20175.3%20L32%20168.7%20L40%20161.9%20L48%20155.5%20L56%20149.7%20L64%20144.7%20L72%20140.5%20L80%20137.1%20L88%20134.4%20L96%20132.3%20L104%20130.7%20L112%20129.5%20L120%20128.6%20L128%20128.1%20L136%20128.0%20L144%20128.5%20L152%20129.7%20L160%20131.7%20L168%20134.6%20L176%20138.4%20L184%20143.0%20L192%20148.1%20L200%20153.6%20L208%20159.0%20L216%20164.0%20L224%20168.2%20L232%20171.4%20L240%20173.3%20L248%20174.0%20L256%20173.5%20L264%20172.0%20L272%20169.9%20L280%20167.6%20L288%20165.6%20L296%20164.2%20L304%20163.8%20L312%20164.6%20L320%20166.7%20L328%20169.9%20L336%20174.2%20L344%20178.9%20L352%20183.8%20L360%20188.3%20L368%20191.8%20L376%20194.1%20L384%20194.8%20L392%20193.8%20L400%20191.2M0%20200.0%20L8%20197.8%20L16%20195.7%20L24%20193.9%20L32%20192.5%20L40%20191.4%20L48%20190.6%20L56%20189.8%20L64%20189.1%20L72%20188.0%20L80%20186.4%20L88%20184.3%20L96%20181.6%20L104%20178.3%20L112%20174.7%20L120%20171.2%20L128%20167.9%20L136%20165.5%20L144%20164.3%20L152%20164.6%20L160%20166.6%20L168%20170.5%20L176%20176.1%20L184%20183.2%20L192%20191.3%20L200%20200.0%20L208%20208.7%20L216%20216.8%20L224%20223.9%20L232%20229.5%20L240%20233.4%20L248%20235.4%20L256%20235.7%20L264%20234.5%20L272%20232.1%20L280%20228.8%20L288%20225.3%20L296%20221.7%20L304%20218.4%20L312%20215.7%20L320%20213.6%20L328%20212.0%20L336%20210.9%20L344%20210.2%20L352%20209.4%20L360%20208.6%20L368%20207.5%20L376%20206.1%20L384%20204.3%20L392%20202.2%20L400%20200.0M0%20208.8%20L8%20206.2%20L16%20205.2%20L24%20205.9%20L32%20208.2%20L40%20211.7%20L48%20216.2%20L56%20221.1%20L64%20225.8%20L72%20230.1%20L80%20233.3%20L88%20235.4%20L96%20236.2%20L104%20235.8%20L112%20234.4%20L120%20232.4%20L128%20230.1%20L136%20228.0%20L144%20226.5%20L152%20226.0%20L160%20226.7%20L168%20228.6%20L176%20231.8%20L184%20236.0%20L192%20241.0%20L200%20246.4%20L208%20251.9%20L216%20257.0%20L224%20261.6%20L232%20265.4%20L240%20268.3%20L248%20270.3%20L256%20271.5%20L264%20272.0%20L272%20271.9%20L280%20271.4%20L288%20270.5%20L296%20269.3%20L304%20267.7%20L312%20265.6%20L320%20262.9%20L328%20259.5%20L336%20255.3%20L344%20250.3%20L352%20244.5%20L360%20238.1%20L368%20231.3%20L376%20224.7%20L384%20218.4%20L392%20213.0%20L400%20208.8M0%20241.9%20L8%20238.5%20L16%20236.9%20L24%20237.2%20L32%20239.3%20L40%20242.9%20L48%20247.7%20L56%20253.3%20L64%20259.1%20L72%20265.0%20L80%20270.4%20L88%20275.3%20L96%20279.6%20L104%20283.2%20L112%20286.2%20L120%20288.8%20L128%20291.2%20L136%20293.3%20L144%20295.4%20L152%20297.5%20L160%20299.4%20L168%20301.1%20L176%20302.4%20L184%20303.2%20L192%20303.4%20L200%20302.8%20L208%20301.5%20L216%20299.6%20L224%20297.3%20L232%20294.8%20L240%20292.4%20L248%20290.3%20L256%20288.9%20L264%20288.3%20L272%20288.6%20L280%20289.6%20L288%20291.1%20L296%20292.9%20L304%20294.6%20L312%20295.7%20L320%20295.9%20L328%20294.8%20L336%20292.2%20L344%20288.1%20L352%20282.6%20L360%20275.9%20L368%20268.5%20L376%20260.8%20L384%20253.5%20L392%20247.1%20L400%20241.9M0%20297.2%20L8%20296.6%20L16%20296.8%20L24%20297.6%20L32%20298.9%20L40%20300.6%20L48%20302.5%20L56%20304.6%20L64%20306.7%20L72%20308.8%20L80%20311.2%20L88%20313.8%20L96%20316.8%20L104%20320.4%20L112%20324.7%20L120%20329.6%20L128%20335.0%20L136%20340.9%20L144%20346.7%20L152%20352.3%20L160%20357.1%20L168%20360.7%20L176%20362.8%20L184%20363.1%20L192%20361.5%20L200%20358.1%20L208%20352.9%20L216%20346.5%20L224%20339.2%20L232%20331.5%20L240%20324.1%20L248%20317.4%20L256%20311.9%20L264%20307.8%20L272%20305.2%20L280%20304.1%20L288%20304.3%20L296%20305.4%20L304%20307.1%20L312%20308.9%20L320%20310.4%20L328%20311.4%20L336%20311.7%20L344%20311.1%20L352%20309.7%20L360%20307.6%20L368%20305.2%20L376%20302.7%20L384%20300.4%20L392%20298.5%20L400%20297.2M0%20353.6%20L8%20359.0%20L16%20364.0%20L24%20368.2%20L32%20371.4%20L40%20373.3%20L48%20374.0%20L56%20373.5%20L64%20372.0%20L72%20369.9%20L80%20367.6%20L88%20365.6%20L96%20364.2%20L104%20363.8%20L112%20364.6%20L120%20366.7%20L128%20369.9%20L136%20374.2%20L144%20378.9%20L152%20383.8%20L160%20388.3%20L168%20391.8%20L176%20394.1%20L184%20394.8%20L192%20393.8%20L200%20391.2%20L208%20387.0%20L216%20381.6%20L224%20375.3%20L232%20368.7%20L240%20361.9%20L248%20355.5%20L256%20349.7%20L264%20344.7%20L272%20340.5%20L280%20337.1%20L288%20334.4%20L296%20332.3%20L304%20330.7%20L312%20329.5%20L320%20328.6%20L328%20328.1%20L336%20328.0%20L344%20328.5%20L352%20329.7%20L360%20331.7%20L368%20334.6%20L376%20338.4%20L384%20343.0%20L392%20348.1%20L400%20353.6M0%20400.0%20L8%20408.7%20L16%20416.8%20L24%20423.9%20L32%20429.5%20L40%20433.4%20L48%20435.4%20L56%20435.7%20L64%20434.5%20L72%20432.1%20L80%20428.8%20L88%20425.3%20L96%20421.7%20L104%20418.4%20L112%20415.7%20L120%20413.6%20L128%20412.0%20L136%20410.9%20L144%20410.2%20L152%20409.4%20L160%20408.6%20L168%20407.5%20L176%20406.1%20L184%20404.3%20L192%20402.2%20L200%20400.0%20L208%20397.8%20L216%20395.7%20L224%20393.9%20L232%20392.5%20L240%20391.4%20L248%20390.6%20L256%20389.8%20L264%20389.1%20L272%20388.0%20L280%20386.4%20L288%20384.3%20L296%20381.6%20L304%20378.3%20L312%20374.7%20L320%20371.2%20L328%20367.9%20L336%20365.5%20L344%20364.3%20L352%20364.6%20L360%20366.6%20L368%20370.5%20L376%20376.1%20L384%20383.2%20L392%20391.3%20L400%20400.0M0%20446.4%20L8%20451.9%20L16%20457.0%20L24%20461.6%20L32%20465.4%20L40%20468.3%20L48%20470.3%20L56%20471.5%20L64%20472.0%20L72%20471.9%20L80%20471.4%20L88%20470.5%20L96%20469.3%20L104%20467.7%20L112%20465.6%20L120%20462.9%20L128%20459.5%20L136%20455.3%20L144%20450.3%20L152%20444.5%20L160%20438.1%20L168%20431.3%20L176%20424.7%20L184%20418.4%20L192%20413.0%20L200%20408.8%20L208%20406.2%20L216%20405.2%20L224%20405.9%20L232%20408.2%20L240%20411.7%20L248%20416.2%20L256%20421.1%20L264%20425.8%20L272%20430.1%20L280%20433.3%20L288%20435.4%20L296%20436.2%20L304%20435.8%20L312%20434.4%20L320%20432.4%20L328%20430.1%20L336%20428.0%20L344%20426.5%20L352%20426.0%20L360%20426.7%20L368%20428.6%20L376%20431.8%20L384%20436.0%20L392%20441.0%20L400%20446.4M0%20502.8%20L8%20501.5%20L16%20499.6%20L24%20497.3%20L32%20494.8%20L40%20492.4%20L48%20490.3%20L56%20488.9%20L64%20488.3%20L72%20488.6%20L80%20489.6%20L88%20491.1%20L96%20492.9%20L104%20494.6%20L112%20495.7%20L120%20495.9%20L128%20494.8%20L136%20492.2%20L144%20488.1%20L152%20482.6%20L160%20475.9%20L168%20468.5%20L176%20460.8%20L184%20453.5%20L192%20447.1%20L200%20441.9%20L208%20438.5%20L216%20436.9%20L224%20437.2%20L232%20439.3%20L240%20442.9%20L248%20447.7%20L256%20453.3%20L264%20459.1%20L272%20465.0%20L280%20470.4%20L288%20475.3%20L296%20479.6%20L304%20483.2%20L312%20486.2%20L320%20488.8%20L328%20491.2%20L336%20493.3%20L344%20495.4%20L352%20497.5%20L360%20499.4%20L368%20501.1%20L376%20502.4%20L384%20503.2%20L392%20503.4%20L400%20502.8%27%20fill%3D%27none%27%20stroke%3D%27black%27%20stroke-width%3D%271.5%27%2F%3E%3C%2Fsvg%3E") 0 0/400px 400px;;animation:flow 30s linear infinite}
@keyframes flow{to{transform:translateX(400px)}}
@media (prefers-reduced-motion:reduce){body:before{animation:none}}
body{transition:background .4s,color .4s;background:var(--bg);color:var(--text);font-family:system-ui,sans-serif;max-width:440px;margin:auto;padding:16px}
a{color:var(--accent);text-decoration:none}
input,select,button,summary{font:inherit;color:var(--text)}
input,select{width:100%;padding:12px;margin:5px 0;background:var(--bg);border:1px solid var(--line);border-radius:12px}
input[type=checkbox]{width:auto;margin-right:8px}
button{padding:10px 14px;border:1px solid var(--line);border-radius:999px;background:var(--card)}
.primary{width:100%;margin-top:8px;background:var(--accent);border:0;color:#fff;font-weight:600}
.box,summary,.row{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:14px;margin:12px 0}
summary{list-style:none;text-align:center;font-weight:600}
h1{font-size:44px;margin:4px 0}
.pill{display:inline-block;padding:9px 14px;border:1px solid var(--line);border-radius:999px;background:var(--card);color:var(--text)}
.brand{display:block;width:100%;margin:18px 0;fill:var(--accent);font-family:system-ui,sans-serif;font-weight:900}
::view-transition-new(root){animation:reveal .6s ease-in-out}
::view-transition-old(root){animation:none}
@keyframes reveal{from{clip-path:circle(0 at 80% 40px)}to{clip-path:circle(150% at 80% 40px)}}
.tonal{background:color-mix(in srgb,var(--accent) 18%,var(--card));border-color:transparent;color:var(--accent);font-weight:600}
.switch{position:relative;width:64px;height:36px;padding:0;vertical-align:middle;margin-right:6px}
.switch span{position:absolute;top:3px;left:3px;width:28px;height:28px;border-radius:50%;background:var(--accent);
display:grid;place-items:center;font-size:16px;transition:transform .4s cubic-bezier(.5,1.6,.4,1)}
.switch span:before{content:"☀️"}
.dark .switch span{transform:translateX(28px) rotate(360deg)}
.dark .switch span:before{content:"🌙"}
.brandlink{display:block;transition:scale .15s}.brandlink:active{scale:.96}
.imports{display:flex;gap:10px}.imports a{flex:1;text-align:center;font-weight:600}
.muted{color:var(--muted);font-size:14px}
</style>
<script>
try{if(localStorage.getItem("theme")=="dark")document.documentElement.classList.add("dark")}catch(e){}
function toggleTheme(){function go(){var d=document.documentElement.classList.toggle("dark");
try{localStorage.setItem("theme",d?"dark":"light")}catch(e){}}
if(document.startViewTransition&&!matchMedia("(prefers-reduced-motion: reduce)").matches)document.startViewTransition(go);else go()}
</script>
"""

ABOUT_PAGE = """
<!doctype html>
<title>About</title>
""" + THEME + """
<a href="/">← Back</a>
<h2>About</h2>
<p>A colourful, phone-friendly expense tracker built with Python and Flask.</p>
<div class="box">
  <b>What you can do</b>
  <ul>
    <li>Add, edit and delete expenses, with a bill photo or PDF</li>
    <li>See totals for all time, this week, this month or one day</li>
    <li>See this month by category and a 20-week heatmap</li>
    <li>Import payments from a PDF statement or a photo</li>
  </ul>
</div>
<div class="box">
  <b>Your data</b>
  <p>Each account has its own data, stored where the app runs. PDFs are read by the app.
  Photos are sent to Google Gemini, using your own API key.</p>
</div>
<div class="box">
  <b>Open source</b>
  <p>MIT License. <a href="https://github.com/soumildev/Expense-Tracker">View the code on GitHub</a></p>
</div>
"""

AUTH_PAGE = """
<!doctype html>
<title>{{ title }}</title>
""" + THEME + """
<h2>{{ title }}</h2>
<p style="color:var(--accent)">{{ error }}</p>
<form class="box" method="post">
  <input type="email" name="email" placeholder="Email" required>
  <input type="password" name="password" placeholder="Password" required>
  <button class="primary">{{ title }}</button>
</form>
<p><a href="{{ other }}">{{ other_text }}</a></p>
"""

PAGE = """
<!doctype html>
<title>Expense Tracker</title>
""" + THEME + """
<style>
.top{display:flex;justify-content:space-between;align-items:center}
.bar{display:flex;justify-content:space-between;align-items:center;margin:-16px -16px 18px;padding:18px 16px;
background:var(--bg);border-bottom:1px solid var(--line)}
.round{color:var(--muted);padding:8px}.bar .switch{margin:0}
.bar .brandlink{display:flex;align-items:center;gap:10px;color:var(--text);font-weight:800;font-size:19px;line-height:1.15}
.bar em{font-style:normal;color:var(--muted)}
.pill svg,.pick svg{vertical-align:middle;margin-right:4px;color:var(--accent)}
.imports{margin-top:16px}.imports .glow{border:1.5px solid var(--accent);padding:13px 8px;
box-shadow:0 0 18px color-mix(in srgb,var(--accent) 35%,transparent)}
summary.card{display:block;text-align:left;padding:22px;margin-top:20px}
.card h1{color:var(--accent);margin:8px 0}.caps{text-transform:uppercase;letter-spacing:.12em}
.track{height:9px;border-radius:9px;background:var(--line);margin:8px 0 10px;overflow:hidden}
.track div{height:100%;border-radius:9px;background:var(--accent);transition:width .8s}
.hint summary{display:flex;justify-content:space-between;background:none;border:0;padding:0;margin:0 0 12px;text-align:left;font-weight:400}
.legend{display:flex;gap:7px;justify-content:center;align-items:center;margin:12px 0}
.legend i{width:11px;height:11px;border-radius:50%}
.seg{display:flex;background:var(--card);border:1px solid var(--line);border-radius:999px;padding:4px}
.seg a{flex:1;text-align:center;padding:9px;border-radius:999px;color:var(--muted)}
.seg a.on{background:var(--accent);color:#fff}
.heat{display:grid;grid-auto-flow:column;grid-template-rows:repeat(7,1fr);gap:3px}
.heat i{aspect-ratio:1;border-radius:3px;background:var(--h0)}
.heat .l1{background:var(--h1)}.heat .l2{background:var(--h2)}
.heat .l3{background:var(--h3)}.heat .l4{background:var(--h4)}
 .heat .sel{outline:2px solid var(--text)}
.wrap{position:relative;margin-bottom:8px}
#tip{position:absolute;display:none;transform:translate(-50%,-100%);background:var(--text);color:var(--bg);
padding:6px 10px;border-radius:10px;font-size:13px;text-align:center;white-space:nowrap;pointer-events:none;z-index:2}
.pick{position:relative;display:block;text-align:center;padding:12px;border:1px solid var(--line);border-radius:12px}
.pick input{position:absolute;inset:0;opacity:0;margin:0;height:100%}
.rail{display:flex;gap:16px;overflow-x:auto;padding:0 8px 28px;margin:0 -16px;
border-top:4px solid var(--muted);scroll-snap-type:x proximity}
.slip{flex:0 0 190px;margin-top:22px;padding:18px 14px 14px;position:relative;color:#222;
border-radius:4px;box-shadow:0 10px 18px #0003;transform-origin:top center;scroll-snap-align:center;
animation:drop .7s ease-out both,sway 2.4s ease-in-out .7s infinite alternate}
.slip:nth-child(even){animation-delay:.15s,.85s}
.slip:active{scale:1.05}
.heat i{animation:pop .4s ease-out both}
.heat i:nth-child(3n){animation-delay:.15s}.heat i:nth-child(3n+1){animation-delay:.3s}
.seg,.box,summary{animation:rise .5s ease-out both}
button{transition:scale .15s}button:active{scale:.93}
@keyframes drop{from{opacity:0;translate:0 -50px;rotate:12deg}to{opacity:1;rotate:-4deg}}
@keyframes pop{from{opacity:0;scale:0}}
@keyframes rise{from{opacity:0;translate:0 16px}}
.slip:before{content:"";position:absolute;top:-30px;left:calc(50% - 7px);width:14px;height:38px;
background:#b98a55;border-radius:4px}
.slip a,.slip button{color:#222;background:#fff9;border:0;font-size:14px;padding:6px 10px;border-radius:999px}
.slip .amt{font-size:32px;font-weight:800;margin:8px 0;border-block:1px dashed #0005;padding:6px 0}
.slip .acts{display:flex;gap:6px;margin-top:10px;flex-wrap:wrap}
.grid{flex-wrap:wrap;justify-content:center;overflow:visible}
.grid .slip{flex-basis:160px}
.Food{background:#ffe9a8}.Travel{background:#cfe0ff}.Shopping{background:#e6d6ff}
.Home{background:#cdf0d3}.Other{background:#ffd9cc}
@keyframes sway{from{rotate:-4deg}to{rotate:4deg}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}}
</style>

<header class="bar">
  <a class="round" href="/account" aria-label="Account">""" + ICONS["user"] + """</a>
  <a class="brandlink" href="/about" aria-label="About Expense Tracker">
    <svg viewBox="0 0 48 48" width="50" height="50" aria-hidden="true"><rect width="48" height="48" rx="11" fill="var(--accent)" opacity=".25"/>
    <rect x="13" y="9" width="26" height="30" rx="4" fill="var(--accent)"/><path d="M10 16h6M10 24h6M10 32h6" stroke="var(--accent)" stroke-width="3" stroke-linecap="round"/>
    <path d="M19 23l5-5 4 3 6-6M29 15h5v5" fill="none" stroke="#fff" stroke-width="2"/><text x="28" y="35" font-size="11" font-weight="700" fill="#fff" text-anchor="middle">₹</text></svg>
    <span>EXPENSE<br><em>TRACKER</em></span></a>
  <button type="button" class="switch" onclick="toggleTheme()" aria-label="Change theme"><span></span></button>
</header>
<div class="top">
  <a class="pill" href="/about">""" + ICONS["info"] + """ About</a>
  <a class="pill" href="/logout">""" + ICONS["logout"] + """ Log out</a>
</div>
<div class="imports">
  <a class="pill glow" href="/import?type=pdf">""" + ICONS["pdf"] + """ Import PDF</a>
  <a class="pill glow" href="/import?type=photo">""" + ICONS["photo"] + """ Import Photo</a>
</div>

<details id="budget" {{ "open" if request.args.get("budget") }}>
<summary class="card">
  <div class="muted caps">{{ label }}</div>
  <h1 id="total">₹{{ "{:,.2f}".format(total) }}</h1>
  <div class="track"><div style="width:{{ used if used < 100 else 100 }}%"></div></div>
  <div class="muted">{% if budget %}Monthly budget: ₹{{ "{:,.2f}".format(budget) }} · ₹{{ "{:,.2f}".format(spent_month) }} this month ({{ used }}% used)
  {% else %}Tap to set a monthly budget{% endif %}</div>
</summary>
<form class="box" method="post" action="/budget">
  <label class="muted">Monthly budget (₹). Leave empty to remove.</label>
  <input name="budget" type="number" step="0.01" min="0" value="{{ budget or '' }}" placeholder="10000">
  <button class="primary">Save budget</button>
</form>
</details>
<script>
(function(){var el=document.getElementById("total"),end={{ total|tojson }},t0;
if(matchMedia("(prefers-reduced-motion: reduce)").matches)return;
function step(t){t0=t0||t;var k=Math.min((t-t0)/900,1);
el.textContent="₹"+(end*(1-Math.pow(1-k,3))).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
if(k<1)requestAnimationFrame(step)}
requestAnimationFrame(step)})();
</script>

<div class="seg">
  <a href="/" class="{{ 'on' if view == 'all' }}">All</a>
  <a href="/?view=week" class="{{ 'on' if view == 'week' }}">Week</a>
  <a href="/?view=month" class="{{ 'on' if view == 'month' }}">Month</a>
</div>

<div class="box">
  <details class="hint"><summary><span><b>Last 20 weeks</b> <span class="muted">· Tap a square to inspect</span></span>""" + ICONS["info"] + """</summary>
  <p class="muted">Each square is one day. A brighter square means more was spent that day.</p></details>
  <div class="wrap">
  <div id="tip"></div>
  <div class="heat">
    {% for d in heat %}
    <i class="l{{ d.level }}" role="button" tabindex="0" data-date="{{ d.date }}" data-total="{{ d.total }}"
       aria-label="{{ d.date }}: ₹{{ d.total }}" onclick="tip(this)"></i>
    {% endfor %}
  </div>
  </div>
  <div class="legend muted">Less <i style="background:var(--h0)"></i><i style="background:var(--h1)"></i><i style="background:var(--h2)"></i><i style="background:var(--h3)"></i><i style="background:var(--h4)"></i> More</div>
  <script>
  function tip(c){var t=document.getElementById("tip"),d=new Date(c.dataset.date+"T00:00");
  document.querySelectorAll(".heat .sel").forEach(function(x){x.classList.remove("sel")});c.classList.add("sel");
  t.innerHTML="<b>₹"+Number(c.dataset.total).toLocaleString("en-IN")+"</b><br>"+
  d.toLocaleDateString("en-IN",{day:"numeric",month:"short"});
  t.style.display="block";var half=t.offsetWidth/2,w=t.parentNode.offsetWidth;
  t.style.left=Math.min(Math.max(c.offsetLeft+c.offsetWidth/2,half),w-half)+"px";t.style.top=(c.offsetTop-6)+"px"}
  </script>
  <form>
    <input type="hidden" name="view" value="day">
    <label class="pick">""" + ICONS["calendar"] + """ {{ day or "Select date" }} ⌄
      <input type="date" name="day" value="{{ day }}" onchange="this.form.submit()"
             onclick="try{this.showPicker()}catch(e){}" aria-label="Select date">
    </label>
  </form>
</div>

<div class="box">
  <div class="muted">This month by category</div>
  {% for name, amount, share in summary %}
  <div class="top" style="margin-top:10px"><span>{{ name }}</span><b>₹{{ "{:,.2f}".format(amount) }}</b></div>
  <div style="height:6px;border-radius:9px;background:var(--h0)"><div style="height:6px;border-radius:9px;background:var(--accent);width:{{ share }}%"></div></div>
  {% else %}
  <p class="muted">Nothing spent yet this month.</p>
  {% endfor %}
</div>

<details id="form" {{ "open" if edit }}>
<summary>{{ "Edit expense" if edit else "+ Add expense" }}</summary>
<form class="box" method="post" enctype="multipart/form-data"
      action="{{ url_for('edit_entry', key=edit.id) if edit else url_for('add') }}">
  <input name="item" placeholder="Item" required value="{{ edit.item if edit }}">
  <input name="amount" type="number" step="0.01" min="0.01" placeholder="Amount ₹"
         required value="{{ edit.amount if edit }}">
  <label class="muted">Date</label>
  <input name="date" type="date" required value="{{ edit.date if edit else today }}">
  <select name="category">
    {% for c in categories %}<option {{ "selected" if edit and edit.category == c }}>{{ c }}</option>{% endfor %}
  </select>
  <label class="muted">Bill (photo or PDF, optional)</label>
  <input name="bill" type="file" accept="image/*,application/pdf">
  <button class="primary">{{ "Save changes" if edit else "Add" }}</button>
  {% if edit %}<p><a href="/">Cancel</a></p>{% endif %}
</form>
</details>

<div class="top">
  <span class="muted">{{ expenses|length }} slips · swipe →</span>
  <button type="button" onclick="document.getElementById('rail').classList.toggle('grid')">▦ Grid</button>
</div>
<div class="rail" id="rail" style="margin-top:14px">
{% for e in expenses %}
  <div class="slip {{ e.category }}">
    <small>{{ e.category|upper }} · {{ e.date }}</small>
    <div class="amt">₹{{ "{:,.0f}".format(e.amount) if e.amount == e.amount|int else "{:,.2f}".format(e.amount) }}</div>
    <b>{{ e.item }}</b>
    <div class="acts">
      {% if e.bill %}<a href="{{ url_for('bill', name=e.bill) }}">📎</a>{% endif %}
      <a href="{{ url_for('home', edit=e.id, _anchor='form') }}">✏️ Edit</a>
      <form method="post" action="{{ url_for('delete', key=e.id) }}"
            onsubmit="return confirm('Delete this expense?')"><button>✕</button></form>
    </div>
  </div>
{% else %}
  <p class="muted" style="margin:24px">Nothing hanging here yet.</p>
{% endfor %}
</div>
"""


@app.route("/")
def home():
    data = load()
    today = date.today()
    view = request.args.get("view", "all")
    day = request.args.get("day", "")
    shown = data
    if view == "week":
        start = today - timedelta(days=today.weekday())  # Monday
        end = start + timedelta(days=6)
        shown = [e for e in data if start.isoformat() <= e["date"] <= end.isoformat()]
    elif view == "month":
        shown = [e for e in data if e["date"].startswith(today.isoformat()[:7])]
    elif view == "day" and day:
        shown = [e for e in data if e["date"] == day]
    shown = sorted(shown, key=lambda e: e["date"], reverse=True)
    edit = next((e for e in data if e["id"] == request.args.get("edit")), None)
    totals = {}
    for e in data:
        totals[e["date"]] = totals.get(e["date"], 0) + e["amount"]
    first = today - timedelta(days=today.weekday() + 7 * 19)
    days = [(first + timedelta(days=i)).isoformat() for i in range((today - first).days + 1)]
    top = max([totals.get(d, 0) for d in days]) or 1
    heat = [{"date": d, "total": round(totals.get(d, 0), 2),
             "level": math.ceil(4 * totals.get(d, 0) / top)} for d in days]
    spent = Counter()
    for e in data:
        if e["date"].startswith(today.isoformat()[:7]):
            spent[e["category"]] += e["amount"]
    month_total = sum(spent.values())
    summary = [(name, amount, round(100 * amount / month_total)) for name, amount in spent.most_common()]
    label = {"all": "Total spent", "week": "This week", "month": "This month"}.get(view, day or "Total spent")
    budget, spent_month = read_budget(), month_spent(data)
    used = round(100 * spent_month / budget, 1) if budget else 0
    return render_template_string(PAGE + NAV_STYLE + NAV, budget=budget, spent_month=spent_month, used=used, heat=heat, label=label, expenses=shown, total=sum(e["amount"] for e in shown),
                                  view=view, day=day, edit=edit, today=today.isoformat(),
                                  categories=CATEGORIES, summary=summary)


LIST_PAGE = """
<!doctype html>
<title>{{ title }}</title>
""" + THEME + NAV_STYLE + """
<h2>{{ title }}</h2>
{% if search %}
<form><input name="q" type="search" value="{{ q }}" placeholder="Item or category" autofocus></form>
{% endif %}
{% for e in expenses %}
<div class="row" style="display:flex;justify-content:space-between;gap:10px">
  <span><b>{{ e.item }}</b><br><span class="muted">{{ e.category }} · {{ e.date }}</span></span>
  <span style="text-align:right"><b>₹{{ "{:,.2f}".format(e.amount) }}</b><br>
  {% if e.bill %}<a href="{{ url_for('bill', name=e.bill) }}">Bill</a> · {% endif %}
  <a href="{{ url_for('home', edit=e.id, _anchor='form') }}">Edit</a></span>
</div>
{% else %}
<p class="muted">{{ empty }}</p>
{% endfor %}
""" + NAV

ALERTS_PAGE = """
<!doctype html>
<title>Alerts</title>
""" + THEME + NAV_STYLE + """
<h2>Alerts</h2>
<div class="box">{{ message }}</div>
<p><a href="/?budget=1#budget">Set monthly budget</a></p>
""" + NAV

ACCOUNT_PAGE = """
<!doctype html>
<title>Account</title>
""" + THEME + NAV_STYLE + """
<h2>Account</h2>
<div class="box"><b>{{ email }}</b><p class="muted">{{ count }} expenses saved</p></div>
<p><a href="/?budget=1#budget">Monthly budget</a></p>
<p><a href="/about">About</a></p>
<p><a href="/logout">Log out</a></p>
""" + NAV


def month_spent(data):
    month = date.today().isoformat()[:7]
    return sum(e["amount"] for e in data if e["date"].startswith(month))


def read_budget():
    path = user_path("budget.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return 0


@app.route("/budget", methods=["POST"])
def set_budget():
    value = request.form.get("budget", "").strip()
    try:
        amount = money(value) if value and value != "0" else 0
    except ValueError:
        abort(400, "Budget must be a number above 0.")
    with open(user_path("budget.json"), "w") as f:
        json.dump(amount, f)
    return redirect("/")


def listing(title, expenses, empty, search=False, q=""):
    expenses = sorted(expenses, key=lambda e: e["date"], reverse=True)
    return render_template_string(LIST_PAGE, title=title, expenses=expenses, empty=empty, search=search, q=q)


@app.route("/bills")
def saved_bills():
    return listing("Saved bills", [e for e in load() if e.get("bill")], "No bills attached yet.")


@app.route("/search")
def search_page():
    q = request.args.get("q", "").strip()
    found = [e for e in load() if q and q.lower() in (e["item"] + " " + e["category"]).lower()]
    return listing("Search", found, "No matches." if q else "Type to search your expenses.", True, q)


@app.route("/alerts")
def alerts():
    budget, spent = read_budget(), month_spent(load())
    if not budget:
        message = "No monthly budget set yet."
    elif spent > budget:
        message = "Over budget by ₹{:,.2f} this month.".format(spent - budget)
    elif spent >= 0.8 * budget:
        message = "Careful: you have used {:.0f}% of this month's budget.".format(100 * spent / budget)
    else:
        message = "You are within budget. ₹{:,.2f} left this month.".format(budget - spent)
    return render_template_string(ALERTS_PAGE, message=message)


@app.route("/account")
def account():
    return render_template_string(ACCOUNT_PAGE, email=session["user"], count=len(load()))


@app.route("/about")
def about():
    return render_template_string(ABOUT_PAGE)


@app.route("/add", methods=["POST"])
def add():
    data = load()
    entry = {"id": uuid.uuid4().hex, "bill": ""}
    read_form(entry)
    data.append(entry)
    save(data)
    return redirect("/")


@app.route("/edit/<key>", methods=["POST"])
def edit_entry(key):
    data = load()
    entry = next((e for e in data if e["id"] == key), None)
    if entry is None:
        abort(404)
    read_form(entry)
    save(data)
    return redirect("/")


@app.route("/delete/<key>", methods=["POST"])
def delete(key):
    data = load()
    for e in data:
        if e["id"] == key:
            remove_bill(e)
    save([e for e in data if e["id"] != key])
    return redirect("/")


@app.route("/bill/<name>")
def bill(name):
    return send_from_directory(user_path("bills"), name)


MONEY = re.compile(r"(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d{1,2})?)")
DECIMAL = re.compile(r"(?<![\d.])(\d[\d,]*\.\d{2})(?![\d.])")
DATE = re.compile(r"^\s*(?:\d{1,4}\s+)?("
                  r"\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|"
                  r"\d{1,2}[\s\-]*[A-Za-z]{3,9}[\s\-,']*(?:\d{4}|\d{2})|"
                  r"[A-Za-z]{3,9}\s*\d{1,2},\s*\d{4})")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def parse_date(text):
    try:
        m = re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})$", text)
        if m:
            d, month, y = map(int, m.groups())
        else:
            m = re.match(r"(\d{1,2})[\s\-]*([A-Za-z]{3})[A-Za-z]*[\s\-,']*(\d{2,4})$", text)
            if m:
                d, name, y = m.groups()
            else:
                name, d, y = re.match(r"([A-Za-z]{3})[A-Za-z]*\s*(\d{1,2}),\s*(\d{4})", text).groups()
            d, month, y = int(d), MONTHS.index(name.lower()) + 1, int(y)
        return date(y + 2000 if y < 100 else y, month, d).isoformat()
    except (ValueError, AttributeError):
        return None


def number(text):
    return float(text.replace(",", ""))


def clean_name(text):
    text = MONEY.sub(" ", DECIMAL.sub(" ", text))
    text = re.sub(r"\d{1,2}:\d{2}\s*([AaPp][Mm])?", " ", text)
    text = re.sub(r"(?i)paid\s*to|debit(ed)?|UPI\s*(transaction\s*)?ID.*|transaction\s*ID.*", " ", text)
    text = re.sub(r"\S*\d{6,}\S*|\S+@\S+", " ", text)  # drop IDs and account numbers
    return " ".join(text.split()).strip(" -/:|")[:40] or "Payment"


def find_payments(text):
    blocks = []
    for line in text.splitlines():
        m = DATE.match(line)
        day = parse_date(m.group(1)) if m else None
        if day:
            blocks.append([day, [line[m.end():]]])
        elif blocks and len(blocks[-1][1]) < 4:
            blocks[-1][1].append(line)

    rows, previous = [], None
    for day, lines in blocks:
        block = " ".join(lines)
        money = MONEY.findall(block)
        if money:  # UPI app statements
            if re.search(r"(?i)received|credited|\bcredit\b(?!\s*card)|refund", block):
                continue
            amount = number(money[0])
            sure = bool(re.search(r"(?i)paid|debit|sent", block))
        else:  # bank statements: amount, then balance
            values = [number(v) for v in DECIMAL.findall(block)]
            if len(values) < 2:
                continue
            balance = values[-1]
            amounts = [v for v in values[:-1] if v > 0]
            if not amounts:
                continue
            amount = amounts[-1]
            last, previous = previous, balance
            if last is not None and abs(last + amount - balance) < 0.01:
                continue  # money came in
            sure = last is not None and abs(last - amount - balance) < 0.01
        if amount > 0:
            rows.append({"date": day, "amount": amount, "item": clean_name(block), "sure": sure})
    return rows


MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]  # second is the backup
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
               ".webp": "image/webp", ".heic": "image/heic"}
PROMPT = ("List the money SPENT shown in this image (passbook, bank or UPI screenshot, receipt or "
          "handwritten list). Ignore money received and balances. For a shop receipt give only the "
          "total. Reply only with a JSON array of objects with keys: date (YYYY-MM-DD, or empty "
          "if not shown), item (short name), amount (number).")


def key_file():
    return user_path("gemini_key.txt")


def read_key():
    if os.path.exists(key_file()):
        with open(key_file()) as f:
            return f.read().strip()
    return ""


def read_image(data, mime, key):
    body = json.dumps({"contents": [{"parts": [
        {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}},
        {"text": PROMPT}]}], "generationConfig": {"responseMimeType": "application/json"}}).encode()
    for model in MODELS:
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            body, {"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=90) as response:
                reply = json.load(response)
            break
        except urllib.error.HTTPError as problem:
            if problem.code in (404, 429, 500, 503) and model != MODELS[-1]:
                continue
            detail = problem.read().decode(errors="replace")
            try:
                detail = json.loads(detail)["error"]["message"]
            except (ValueError, KeyError, TypeError):
                pass
            raise RuntimeError(f"Gemini error {problem.code}: {detail[:200]}")
    parts = reply["candidates"][0]["content"]["parts"]
    rows = []
    for entry in json.loads("".join(p.get("text", "") for p in parts)):
        try:
            amount = float(str(entry["amount"]).replace(",", ""))
        except (KeyError, ValueError, TypeError):
            continue
        try:
            day, sure = date.fromisoformat(entry.get("date", "")).isoformat(), True
        except (ValueError, TypeError):
            day, sure = date.today().isoformat(), False
        if amount > 0:
            rows.append({"date": day, "amount": amount, "sure": sure,
                         "item": str(entry.get("item") or "Payment")[:40]})
    return rows


IMPORT_PAGE = """
<!doctype html>
<title>Import</title>
""" + THEME + """
<a href="/">← Back</a>
<h2>Import {{ "PDF" if kind == "pdf" else "photo" if kind == "photo" else "" }}</h2>
<p style="color:var(--accent)">{{ error }}</p>
<form method="post" enctype="multipart/form-data" action="/import?type={{ kind }}">
  <input type="file" name="file" required
         accept="{{ 'application/pdf' if kind == 'pdf' else 'image/*' if kind == 'photo' else 'image/*,application/pdf' }}">
  {% if kind != "photo" %}
  <input type="password" name="password" placeholder="PDF password (if any)">
  {% endif %}
  {% if not has_key and kind != "pdf" %}
  <input type="password" name="key" placeholder="Gemini API key (only for photos, once)">
  {% endif %}
  <p class="muted">PDFs are read by this app. Photos are sent to Google Gemini,
  so crop out names, account numbers and balances.</p>
  <button class="primary">Read file</button>
</form>
{% if rows %}
<p>{{ rows|length }} payments found. Tick the ones to add.</p>
<form method="post" action="/import/confirm">
  <input type="hidden" name="count" value="{{ rows|length }}">
  {% for r in rows %}
  <div class="row">
    <label><input type="checkbox" name="pick{{ loop.index0 }}" {{ "checked" if r.sure and not r.dup }}>
      Add this</label>
    {% if r.dup %}<b>Duplicate</b>{% elif not r.sure %}<b>Please check</b>{% endif %}
    <input type="date" name="date{{ loop.index0 }}" value="{{ r.date }}" required>
    <input type="number" step="0.01" min="0.01" name="amount{{ loop.index0 }}" value="{{ r.amount }}" required>
    <input name="item{{ loop.index0 }}" value="{{ r.item }}">
    <select name="category{{ loop.index0 }}">
      {% for c in categories %}<option {{ "selected" if c == "Other" }}>{{ c }}</option>{% endfor %}
    </select>
  </div>
  {% endfor %}
  <button class="primary">Add ticked</button>
</form>
{% endif %}
"""


@app.route("/import", methods=["GET", "POST"])
def import_pdf():
    rows, error = [], ""
    if request.method == "POST":
        try:
            upload = request.files["file"]
            ext = os.path.splitext(upload.filename)[1].lower()
            if ext == ".pdf":
                from pypdf import PdfReader
                reader = PdfReader(upload)
                if reader.is_encrypted and not reader.decrypt(request.form.get("password", "")):
                    error = "Wrong password."
                else:
                    rows = find_payments("\n".join(page.extract_text() for page in reader.pages))
            elif ext in IMAGE_TYPES:
                new_key = request.form.get("key", "").strip()
                if new_key:
                    with open(key_file(), "w") as f:
                        f.write(new_key)
                if read_key():
                    rows = read_image(upload.read(), IMAGE_TYPES[ext], read_key())
                else:
                    error = "Add your Gemini API key to read photos."
            else:
                error = "Choose a photo or a PDF."
            if not rows and not error:
                error = "No payments found in this file."
        except Exception as problem:
            error = f"Could not read the file: {problem}"
            if "Gemini error" in error and os.path.exists(key_file()) and "API key" in error:
                os.remove(key_file())  # wrong key: ask again
    saved = Counter((e["date"], round(e["amount"], 2)) for e in load())
    for row in rows:
        key = (row["date"], round(row["amount"], 2))
        row["dup"] = saved[key] > 0
        saved[key] -= 1
    return render_template_string(IMPORT_PAGE, rows=rows, error=error, categories=CATEGORIES,
                                  has_key=bool(read_key()),
                                  kind=request.args.get("type", ""))


@app.route("/import/confirm", methods=["POST"])
def confirm_import():
    data = load()
    form = request.form
    for i in range(int(form.get("count", 0))):
        if f"pick{i}" in form:
            category = form.get(f"category{i}")
            try:
                amount = money(form.get(f"amount{i}", ""))
                day = date.fromisoformat(form.get(f"date{i}", "")).isoformat()
            except ValueError:
                continue
            data.append({"id": uuid.uuid4().hex, "item": form.get(f"item{i}", "").strip() or "Payment",
                         "amount": amount, "date": day,
                         "category": category if category in CATEGORIES else "Other", "bill": ""})
    save(data)
    return redirect("/")


if __name__ == "__main__":
    app.run()
