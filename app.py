import base64
import calendar
import csv
import io
import json
import math
import os
import re
import secrets
import shutil
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter
from datetime import date, timedelta

from flask import (Flask, abort, g, redirect, render_template, request, send_file,
                   send_from_directory, session, url_for)
from markupsafe import Markup
from werkzeug.security import check_password_hash, generate_password_hash

APP_NAME = "Expense Tracker"
BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("DATA_DIR") or os.path.join(BASE, "data")
DEFAULT_CATEGORIES = ["Food", "Travel", "Shopping", "Home", "Other"]
CURRENCIES = [
    ("₹", "Indian Rupee (₹)"), ("$", "US Dollar ($)"), ("€", "Euro (€)"),
    ("£", "British Pound (£)"), ("¥", "Yen (¥)"), ("₩", "Korean Won (₩)"),
    ("A$", "Australian Dollar (A$)"), ("C$", "Canadian Dollar (C$)"),
    ("R$", "Brazilian Real (R$)"),
]
FREQS = {"weekly": "Every week", "monthly": "Every month", "yearly": "Every year"}
ALLOWED = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf"}
MAX_FAILS = 5
LOCK_SECONDS = 300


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
app.config["SESSION_COOKIE_HTTPONLY"] = True
# Turn this on when the site is served over HTTPS.
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "") == "1"

FAILED_LOGINS = {}  # "address|email" -> [count, blocked_until]


def users_file():
    return os.path.join(DATA, "users.json")


def load_users():
    if os.path.exists(users_file()):
        with open(users_file()) as f:
            return json.load(f)
    return {}


def save_users(users):
    os.makedirs(DATA, exist_ok=True)
    with open(users_file() + ".tmp", "w") as f:
        json.dump(users, f, indent=1)
    os.replace(users_file() + ".tmp", users_file())


def user_path(name):
    """Every account has its own folder."""
    return os.path.join(DATA, g.user, name)


def read_json(name, default):
    try:
        with open(user_path(name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(name, value):
    path = user_path(name)
    with open(path + ".tmp", "w") as f:
        json.dump(value, f, indent=1, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def adopt_old_files(folder):
    """The first account takes over data saved before logins existed."""
    for name in ("expenses.json", "expenses_v2.json", "bills", "gemini_key.txt"):
        old = os.path.join(BASE, name)
        if os.path.exists(old):
            os.rename(old, os.path.join(folder, name))


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def tell(text):
    """Show a one-time message on the next page."""
    session["note"] = text


def safe_next(fallback="/"):
    """Only allow redirects inside this site."""
    target = request.form.get("next") or request.args.get("next") or ""
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return fallback


@app.before_request
def prepare():
    if request.endpoint == "static":
        return None
    if request.method == "POST":
        sent = request.form.get("csrf") or request.headers.get("X-CSRF-Token", "")
        if not sent or sent != session.get("csrf"):
            abort(400, "This form is out of date. Reload the page and try again.")
    if request.endpoint in ("signup", "login"):
        return None
    user = load_users().get(session.get("user", ""))
    if not user:
        return redirect(url_for("login"))
    g.user = user["id"]
    g.email = session["user"]
    return None


@app.context_processor
def template_globals():
    logged_in = bool(g.get("user"))
    cur, week_start, cats = "₹", 0, list(DEFAULT_CATEGORIES)
    if logged_in:
        saved = settings()
        cur, week_start = saved["currency"], saved["week_start"]
        cats = categories()
    g.cur = cur
    return {
        "csrf": csrf_token(), "icons": ICONS, "cur": cur, "week_start": week_start,
        "nav_categories": cats, "note": session.pop("note", ""), "logged_in": logged_in,
        "email": g.get("email", ""), "app_name": APP_NAME,
    }


@app.template_filter("money")
def money_filter(value):
    return "{}{:,.2f}".format(g.get("cur", "₹"), float(value or 0))


@app.template_filter("amount")
def amount_filter(value):
    value = float(value or 0)
    return "{:,.0f}".format(value) if value == int(value) else "{:,.2f}".format(value)


@app.template_filter("slug")
def slug_filter(value):
    return re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-")


@app.errorhandler(400)
@app.errorhandler(404)
def http_error(error):
    message = getattr(error, "description", "") or "Something went wrong."
    return render_template("error.html", code=error.code, message=message), error.code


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
            save_users(users)
            session["user"] = email
            return redirect("/")
    return render_template("auth.html", title="Sign up", error=error,
                           other="/login", other_text="I already have an account")


@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        key = (request.remote_addr or "") + "|" + email
        count, blocked_until = FAILED_LOGINS.get(key, (0, 0))
        if time.time() < blocked_until:
            error = "Too many tries. Wait 5 minutes and try again."
            return render_template("auth.html", title="Log in", error=error,
                                   other="/signup", other_text="Create an account"), 429
        user = load_users().get(email)
        if user and check_password_hash(user["password"], request.form.get("password", "")):
            FAILED_LOGINS.pop(key, None)
            session["user"] = email
            return redirect("/")
        count = count + 1 if time.time() >= blocked_until else 1
        FAILED_LOGINS[key] = (count, time.time() + LOCK_SECONDS if count >= MAX_FAILS else 0)
        error = "Wrong email or password."
    return render_template("auth.html", title="Log in", error=error,
                           other="/signup", other_text="Create an account")


@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect("/login")


# ---------------------------------------------------------------- data files

def save(data):
    write_json("expenses_v2.json", data)


def load():
    path = user_path("expenses_v2.json")
    if os.path.exists(path):
        with open(path) as f:
            data = json.load(f)
    else:
        data = []
        old = user_path("expenses.json")
        if os.path.exists(old):  # copy old entries once
            with open(old) as f:
                for item, amount in json.load(f):
                    data.append({"id": uuid.uuid4().hex, "item": item, "amount": amount,
                                 "date": date.today().isoformat(), "category": "Other", "bill": ""})
            save(data)
    for entry in data:
        entry.setdefault("bill", "")
        entry.setdefault("category", "Other")
        if entry.get("kind") not in ("expense", "income"):
            entry["kind"] = "expense"
    return data


def settings():
    saved = read_json("settings.json", {})
    result = {"currency": "₹", "week_start": 0}
    if isinstance(saved, dict):
        if saved.get("currency") in [code for code, _ in CURRENCIES]:
            result["currency"] = saved["currency"]
        if saved.get("week_start") in (0, 6):
            result["week_start"] = saved["week_start"]
    return result


def custom_categories():
    saved = read_json("categories.json", [])
    if not isinstance(saved, list):
        return []
    return [c.strip() for c in saved if isinstance(c, str) and c.strip()]


def categories():
    names = list(DEFAULT_CATEGORIES)
    for name in custom_categories():
        if name not in names:
            names.append(name)
    return names


def read_budget():
    """Returns (monthly limit, {category: limit})."""
    saved = read_json("budget.json", 0)
    if isinstance(saved, dict):
        cats = saved.get("categories", {}) if isinstance(saved.get("categories"), dict) else {}
        try:
            monthly = float(saved.get("monthly") or 0)
        except (TypeError, ValueError):
            monthly = 0
        clean = {}
        for name, limit in cats.items():
            try:
                if float(limit) > 0:
                    clean[name] = float(limit)
            except (TypeError, ValueError):
                pass
        return monthly, clean
    try:
        return float(saved or 0), {}
    except (TypeError, ValueError):
        return 0, {}


def money(value):
    """A positive, real number; anything else raises ValueError."""
    amount = float(value)
    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("bad amount")
    return amount


def remove_bill(entry):
    if entry.get("bill"):
        path = os.path.join(user_path("bills"), entry["bill"])
        if os.path.exists(path):
            os.remove(path)


def read_form(entry):
    item = request.form.get("item", "").strip()
    if not item:
        abort(400, "Give this entry a name.")
    entry["item"] = item[:80]
    try:
        entry["amount"] = money(request.form.get("amount", ""))
        entry["date"] = date.fromisoformat(request.form.get("date", "")).isoformat()
    except ValueError:
        abort(400, "Check the amount and date.")
    category = request.form.get("category")
    entry["category"] = category if category in categories() else "Other"
    kind = request.form.get("kind")
    if kind in ("expense", "income"):
        entry["kind"] = kind
    else:
        entry.setdefault("kind", "expense")

    if request.form.get("remove_bill"):
        remove_bill(entry)
        entry["bill"] = ""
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


# -------------------------------------------------------------- recurring

def next_date(day, freq):
    if freq == "weekly":
        return day + timedelta(days=7)
    months = 1 if freq == "monthly" else 12
    year = day.year + (day.month - 1 + months) // 12
    month = (day.month - 1 + months) % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def run_recurring():
    """Add any recurring entries that are due by today."""
    rules = read_json("recurring.json", [])
    if not isinstance(rules, list) or not rules:
        return
    data = load()
    today = date.today()
    new_entries, rules_changed = 0, False
    for rule in rules:
        if not rule.get("active", True):
            continue
        try:
            due = date.fromisoformat(rule.get("next", ""))
            amount = money(rule.get("amount"))
            freq = rule["freq"] if rule.get("freq") in FREQS else "monthly"
        except (KeyError, ValueError, TypeError):
            continue
        guard = 0
        while due <= today and guard < 400:
            data.append({"id": uuid.uuid4().hex, "item": rule.get("item", "Payment"),
                         "amount": amount, "date": due.isoformat(),
                         "category": rule.get("category", "Other"), "bill": "",
                         "kind": rule.get("kind", "expense"), "repeat": freq,
                         "rule": rule.get("id", "")})
            due = next_date(due, freq)
            guard += 1
            new_entries += 1
        if due.isoformat() != rule.get("next"):
            rule["next"] = due.isoformat()
            rules_changed = True
    if new_entries:
        save(data)
    if rules_changed:
        write_json("recurring.json", rules)


# ----------------------------------------------------------------- views

def icon(d):
    return Markup('<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" '
                  'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
                  '<path d="' + d + '"/></svg>')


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
    "plus": icon("M12 5v14M5 12h14"),
    "repeat": icon("M4 12a8 8 0 0 1 14-5l2 2M20 4v5h-5M20 12a8 8 0 0 1-14 5l-2-2M4 20v-5h5"),
    "upload": icon("M12 16V4M7 9l5-5 5 5M4 20h16"),
    "download": icon("M12 4v12M7 11l5 5 5-5M4 20h16"),
    "key": icon("M14 7a4 4 0 1 1-3.5 6L4 19.5V21H2v-3l7-7A4 4 0 0 1 14 7zM16 8h.01"),
    "lock": icon("M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3"),
    "trash": icon("M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"),
    "tag": icon("M4 12l8-8h8v8l-8 8zM16 8h.01"),
    "trend": icon("M4 17l6-6 4 4 6-8M14 7h6v6"),
    "check": icon("M5 12l5 5 9-10"),
}


@app.route("/")
def home():
    run_recurring()
    data = load()
    today = date.today()
    saved = settings()
    first_day = saved["week_start"]  # 0 = Monday, 6 = Sunday
    view = request.args.get("view", "all")
    day = request.args.get("day", "")
    shown = data
    if view == "week":
        start = today - timedelta(days=(today.weekday() - first_day) % 7)
        end = start + timedelta(days=6)
        shown = [e for e in data if start.isoformat() <= e["date"] <= end.isoformat()]
    elif view == "month":
        shown = [e for e in data if e["date"].startswith(today.isoformat()[:7])]
    elif view == "day" and day:
        shown = [e for e in data if e["date"] == day]
    shown = sorted(shown, key=lambda e: (e["date"], str(e.get("created", ""))), reverse=True)

    # Heatmap uses expenses only.
    totals = {}
    for e in data:
        if e["kind"] == "expense":
            totals[e["date"]] = totals.get(e["date"], 0) + e["amount"]
    first = today - timedelta(days=(today.weekday() - first_day) % 7 + 7 * 19)
    days = [(first + timedelta(days=i)).isoformat() for i in range((today - first).days + 1)]
    top = max([totals.get(d, 0) for d in days]) or 1
    heat = [{"date": d, "total": round(totals.get(d, 0), 2),
             "level": math.ceil(4 * totals.get(d, 0) / top)} for d in days]

    budget, cat_limits = read_budget()
    month = today.isoformat()[:7]
    spent_by = Counter()
    received_month = 0.0
    for e in data:
        if e["date"].startswith(month):
            if e["kind"] == "income":
                received_month += e["amount"]
            else:
                spent_by[e["category"]] += e["amount"]
    month_total = sum(spent_by.values())
    summary = []
    for name, amount in spent_by.most_common():
        limit = cat_limits.get(name, 0)
        summary.append({"name": name, "amount": amount,
                        "share": round(100 * amount / month_total) if month_total else 0,
                        "limit": limit, "over": bool(limit and amount > limit),
                        "near": bool(limit and amount >= 0.8 * limit and amount <= limit)})
    used = round(100 * month_total / budget, 1) if budget else 0

    shown_total = sum(e["amount"] for e in shown if e["kind"] == "expense")
    shown_income = sum(e["amount"] for e in shown if e["kind"] == "income")
    label = {"all": "Total spent", "week": "This week", "month": "This month"}.get(view, day or "Total spent")
    edit = next((e for e in data if e["id"] == request.args.get("edit")), None)
    next_url = (request.full_path or "/").rstrip("?")

    return render_template("home.html", budget=budget, spent_month=month_total,
                           received_month=received_month, used=used, heat=heat, label=label,
                           expenses=shown, total=shown_total, received=shown_income,
                           view=view, day=day, edit=edit, today=today.isoformat(),
                           summary=summary, cat_limits=cat_limits,
                           trend=trend(data, today), next_url=next_url)


def trend(data, today, count=6):
    """Spending and income for the last few months, oldest first."""
    months = []
    year, month = today.year, today.month
    for _ in range(count):
        months.append((year, month))
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    months.reverse()
    spent = Counter()
    received = Counter()
    for e in data:
        key = e["date"][:7]
        if e["kind"] == "income":
            received[key] += e["amount"]
        else:
            spent[key] += e["amount"]
    top = max([spent.get("%04d-%02d" % m, 0) for m in months] +
              [received.get("%04d-%02d" % m, 0) for m in months]) or 1
    bars = []
    for y, m in months:
        key = "%04d-%02d" % (y, m)
        bars.append({"label": calendar.month_abbr[m], "spent": spent.get(key, 0),
                     "income": received.get(key, 0),
                     "spent_pct": round(100 * spent.get(key, 0) / top, 1),
                     "income_pct": round(100 * received.get(key, 0) / top, 1)})
    return bars


@app.route("/add", methods=["POST"])
def add():
    data = load()
    entry = {"id": uuid.uuid4().hex, "bill": "", "kind": "expense",
             "created": time.time()}
    read_form(entry)
    data.append(entry)
    save(data)
    tell("Saved “{}”.".format(entry["item"]))
    return redirect(safe_next())


@app.route("/edit/<key>", methods=["POST"])
def edit_entry(key):
    data = load()
    entry = next((e for e in data if e["id"] == key), None)
    if entry is None:
        abort(404)
    read_form(entry)
    save(data)
    tell("Changes saved.")
    return redirect(safe_next())


@app.route("/delete/<key>", methods=["POST"])
def delete(key):
    data = load()
    for e in data:
        if e["id"] == key:
            remove_bill(e)
    save([e for e in data if e["id"] != key])
    tell("Entry deleted.")
    return redirect(safe_next())


@app.route("/bill/<name>")
def bill(name):
    return send_from_directory(user_path("bills"), name)


@app.route("/budget", methods=["POST"])
def set_budget():
    value = request.form.get("budget", "").strip()
    try:
        if value and value != "0":
            monthly = money(value)
        else:
            monthly = 0
    except ValueError:
        abort(400, "Budget must be a number above 0.")
    limits = {}
    for name in categories():
        raw = request.form.get("cat_" + name, "").strip()
        if not raw or raw == "0":
            continue
        try:
            limits[name] = money(raw)
        except ValueError:
            abort(400, "Category budgets must be numbers above 0.")
    write_json("budget.json", {"monthly": monthly, "categories": limits})
    tell("Budget saved.")
    return redirect(safe_next("/?budget=1#budget"))


@app.route("/bills")
def saved_bills():
    rows = [e for e in load() if e.get("bill")]
    return render_template("list.html", title="Saved bills",
                           expenses=sorted_rows(rows), empty="No bills attached yet.",
                           search=False, q="", next_url="/bills",
                           crumb="bills", icon="bills")


@app.route("/search")
def search_page():
    q = request.args.get("q", "").strip()
    found = []
    if q:
        for e in load():
            hay = " ".join([e["item"], e["category"], "income" if e["kind"] == "income" else "expense"])
            if q.lower() in hay.lower():
                found.append(e)
    empty = "No matches." if q else "Type to search your expenses."
    return render_template("list.html", title="Search", expenses=sorted_rows(found),
                           empty=empty, search=True, q=q, next_url="/search?q=" + q,
                           crumb="search", icon="search")


def sorted_rows(rows):
    return sorted(rows, key=lambda e: e["date"], reverse=True)


@app.route("/alerts")
def alerts():
    data = load()
    today = date.today()
    budget, month_total, cat_rows, _ = budget_status(data, today)
    if not budget and not cat_rows:
        message, level = "No monthly budget set yet.", "plain"
    elif budget and month_total > budget:
        message, level = "Over budget by {} this month.".format(money_or(month_total - budget)), "bad"
    elif budget and month_total >= 0.8 * budget:
        message, level = "Careful: you have used {:.0f}% of this month's budget.".format(100 * month_total / budget), "warn"
    elif budget:
        message, level = "You are within budget. {} left this month.".format(money_or(budget - month_total)), "ok"
    else:
        message, level = "You have no overall budget. Category budgets are shown below.", "plain"
    return render_template("alerts.html", message=message, level=level, cat_rows=cat_rows,
                           budget=budget, today=today.isoformat())


def money_or(value):
    return "{}{:,.2f}".format(g.get("cur", "₹"), value)


def budget_status(data, today):
    budget, limits = read_budget()
    month = today.isoformat()[:7]
    spent = Counter()
    for e in data:
        if e["kind"] == "expense" and e["date"].startswith(month):
            spent[e["category"]] += e["amount"]
    rows = []
    for name, limit in limits.items():
        used = spent.get(name, 0)
        rows.append({"name": name, "limit": limit, "spent": used,
                     "pct": round(100 * used / limit, 1) if limit else 0,
                     "over": used > limit, "near": 0.8 * limit <= used <= limit})
    rows.sort(key=lambda r: r["pct"], reverse=True)
    return budget, sum(spent.values()), rows, spent


@app.route("/account")
def account():
    rules = read_json("recurring.json", [])
    active = len([r for r in rules if isinstance(r, dict) and r.get("active", True)])
    return render_template("account.html", count=len(load()), custom=custom_categories(),
                           has_key=bool(read_key()), active_rules=active,
                           currencies=CURRENCIES)


@app.route("/account/settings", methods=["POST"])
def save_settings():
    currency = request.form.get("currency", "₹")
    week_start = request.form.get("week_start", "0")
    if currency not in [code for code, _ in CURRENCIES] or week_start not in ("0", "6"):
        abort(400, "Pick one of the listed options.")
    write_json("settings.json", {"currency": currency, "week_start": int(week_start)})
    tell("Settings saved.")
    return redirect("/account")


@app.route("/account/password", methods=["POST"])
def change_password():
    email = session["user"]
    users = load_users()
    current = request.form.get("current", "")
    new = request.form.get("new", "")
    if not check_password_hash(users[email]["password"], current):
        tell("Current password is not correct.")
    elif len(new) < 6:
        tell("New password needs at least 6 characters.")
    else:
        users[email]["password"] = generate_password_hash(new, method="pbkdf2:sha256")
        save_users(users)
        tell("Password changed.")
    return redirect("/account")


@app.route("/account/gemini/remove", methods=["POST"])
def remove_gemini_key():
    if os.path.exists(key_file()):
        os.remove(key_file())
        tell("Gemini API key removed.")
    return redirect("/account")


@app.route("/categories", methods=["POST"])
def add_category():
    name = " ".join(request.form.get("name", "").split())[:24]
    custom = custom_categories()
    if not name:
        tell("Type a category name first.")
    elif len(name) < 2 or "," in name or name[0].isdigit():
        tell("Use a short name with letters, like “Pets” or “Gym”.")
    elif name.lower() in [c.lower() for c in categories()]:
        tell("“{}” already exists.".format(name))
    elif len(custom) >= 20:
        tell("You already have 20 custom categories.")
    else:
        custom.append(name)
        write_json("categories.json", custom)
        tell("Category “{}” added.".format(name))
    return redirect("/account#categories")


@app.route("/categories/delete", methods=["POST"])
def delete_category():
    name = request.form.get("name", "")
    custom = [c for c in custom_categories() if c != name]
    write_json("categories.json", custom)
    tell("Category removed. Old entries keep their name.")
    return redirect("/account#categories")


@app.route("/account/delete", methods=["POST"])
def delete_account():
    email = session["user"]
    users = load_users()
    password = request.form.get("password", "")
    if not check_password_hash(users[email]["password"], password):
        tell("Password is not correct. Account not deleted.")
        return redirect("/account")
    folder = os.path.join(DATA, users[email]["id"])
    shutil.rmtree(folder, ignore_errors=True)
    users.pop(email)
    save_users(users)
    session.clear()
    tell("Your account and all its data were deleted.")
    return redirect("/signup")


@app.route("/export/<fmt>")
def export(fmt):
    data = sorted_rows(load())
    if fmt == "json":
        payload = json.dumps(data, indent=1, ensure_ascii=False).encode("utf-8")
        mimetype, name = "application/json", "expense-tracker-backup-{}.json".format(date.today().isoformat())
    elif fmt == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["date", "item", "amount", "category", "kind"])
        for e in data:
            writer.writerow([e["date"], e["item"], e["amount"], e["category"], e["kind"]])
        payload = out.getvalue().encode("utf-8")
        mimetype, name = "text/csv", "expenses-{}.csv".format(date.today().isoformat())
    else:
        abort(404)
    return send_file(io.BytesIO(payload), mimetype=mimetype, as_attachment=True, download_name=name)


@app.route("/import-data", methods=["POST"])
def import_data():
    upload = request.files.get("file")
    if not upload or not upload.filename:
        tell("Choose a CSV or JSON file first.")
        return redirect("/account#data")
    ext = os.path.splitext(upload.filename)[1].lower()
    raw = upload.read().decode("utf-8-sig", errors="replace")
    rows = []
    try:
        if ext == ".json":
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                parsed = parsed.get("expenses", [])
            if not isinstance(parsed, list):
                raise ValueError
            rows = [r for r in parsed if isinstance(r, dict)]
        elif ext == ".csv":
            rows = [r for r in csv.DictReader(io.StringIO(raw)) if isinstance(r, dict)]
        else:
            tell("Choose a CSV or JSON file exported from Expense Tracker.")
            return redirect("/account#data")
    except (ValueError, csv.Error):
        tell("That file could not be read. Choose a CSV or JSON backup.")
        return redirect("/account#data")

    data = load()
    seen = {(e["date"], round(e["amount"], 2), e["item"].lower()) for e in data}
    added = skipped = 0
    for row in rows:
        item = str(row.get("item", "")).strip()[:80]
        category = str(row.get("category", "Other")).strip()
        kind = "income" if str(row.get("kind", "")).strip().lower() == "income" else "expense"
        try:
            amount = money(row.get("amount", ""))
            day = date.fromisoformat(str(row.get("date", ""))[:10]).isoformat()
        except (ValueError, TypeError):
            skipped += 1
            continue
        if not item:
            item = "Payment"
        mark = (day, round(amount, 2), item.lower())
        if mark in seen:
            skipped += 1
            continue
        seen.add(mark)
        data.append({"id": uuid.uuid4().hex, "item": item, "amount": amount, "date": day,
                     "category": category if category in categories() else "Other",
                     "bill": "", "kind": kind, "created": time.time()})
        added += 1
    save(data)
    tell("Imported {} entries. Skipped {} rows (duplicates or bad data).".format(added, skipped))
    return redirect("/account#data")


@app.route("/about")
def about():
    return render_template("about.html")


# --------------------------------------------------------------- recurring

@app.route("/recurring", methods=["GET", "POST"])
def recurring():
    rules = read_json("recurring.json", [])
    if not isinstance(rules, list):
        rules = []
    if request.method == "POST":
        item = request.form.get("item", "").strip()
        try:
            amount = money(request.form.get("amount", ""))
            start = date.fromisoformat(request.form.get("next") or date.today().isoformat())
        except ValueError:
            abort(400, "Check the amount and start date.")
        if not item:
            abort(400, "Give the payment a name.")
        category = request.form.get("category")
        kind = request.form.get("kind")
        freq = request.form.get("freq")
        rules.append({"id": uuid.uuid4().hex, "item": item[:80], "amount": amount,
                      "category": category if category in categories() else "Other",
                      "kind": kind if kind in ("expense", "income") else "expense",
                      "freq": freq if freq in FREQS else "monthly",
                      "next": start.isoformat(), "active": True})
        write_json("recurring.json", rules)
        tell("Recurring payment saved. Due entries are added when you open the home page.")
        return redirect("/recurring")
    rules.sort(key=lambda r: str(r.get("next", "")))
    return render_template("recurring.html", rules=rules, freqs=FREQS, today=date.today().isoformat())


@app.route("/recurring/<key>/toggle", methods=["POST"])
def toggle_recurring(key):
    rules = read_json("recurring.json", [])
    for rule in rules:
        if rule.get("id") == key:
            rule["active"] = not rule.get("active", True)
            tell("Recurring payment paused." if not rule["active"] else "Recurring payment resumed.")
    write_json("recurring.json", rules)
    return redirect("/recurring")


@app.route("/recurring/<key>/delete", methods=["POST"])
def delete_recurring(key):
    rules = read_json("recurring.json", [])
    write_json("recurring.json", [r for r in rules if r.get("id") != key])
    tell("Recurring payment removed. Old entries stay.")
    return redirect("/recurring")


# ------------------------------------------------------------ import files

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
    text = DECIMAL.sub(" ", MONEY.sub(" ", text))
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
    return render_template("import.html", rows=rows, error=error,
                           has_key=bool(read_key()), kind=request.args.get("type", ""))


@app.route("/import/confirm", methods=["POST"])
def confirm_import():
    data = load()
    form = request.form
    added = 0
    try:
        count = int(form.get("count", 0))
    except ValueError:
        count = 0
    for i in range(count):
        if f"pick{i}" in form:
            category = form.get(f"category{i}")
            try:
                amount = money(form.get(f"amount{i}", ""))
                day = date.fromisoformat(form.get(f"date{i}", "")).isoformat()
            except ValueError:
                continue
            data.append({"id": uuid.uuid4().hex, "item": form.get(f"item{i}", "").strip() or "Payment",
                         "amount": amount, "date": day,
                         "category": category if category in categories() else "Other",
                         "bill": "", "kind": "expense", "created": time.time()})
            added += 1
    save(data)
    tell("Added {} entries.".format(added))
    return redirect("/")


if __name__ == "__main__":
    app.run()
