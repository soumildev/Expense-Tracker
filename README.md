# Expense Tracker

A small, friendly expense tracker that runs in your browser. Python and Flask,
with a phone-first interface, light and dark themes, and your choice of currency.

## Features

### Track

- **Expenses and income:** add, edit and delete entries. Each entry has a name,
  amount, date, category and type (expense or income). Totals show what you
  spent, what came in, and the balance for the range you pick.
- **Views:** see all time, this week, this month or one selected day. The app
  remembers the view after you add, edit or delete an entry.
- **Bills:** attach a photo or PDF to any entry. Open it from the entry, the
  saved bills page or the search page. While editing you can replace the bill
  or remove it.
- **Categories:** five default categories (Food, Travel, Shopping, Home, Other)
  plus your own. Add and remove your own categories on the account page.
- **Recurring entries:** add rent, subscriptions or salary once. Pick weekly,
  monthly or yearly. Due entries are added when you open the home page. Pause
  or remove a rule at any time.
- **Search:** search by item, category or type.

### Understand

- **Heatmap:** a 20-week calendar of daily spending. Tap a square (or press
  Enter on it) to see that day's total. A day picker sits below it.
- **This month by category:** a bar for each category, with budget status when
  a category budget is set.
- **Spending trend:** six-month bar chart of money spent and received.
- **Monthly budget:** tap the total card to set it. A bar shows how much is
  used. Set it to empty or 0 to remove it.
- **Category budgets:** optional monthly limits for single categories.
- **Alerts:** shows if you are under budget, near the limit (80%) or over it,
  plus the state of each category budget.

### Move data in and out

- **Import PDF:** read a bank or UPI statement PDF (password-protected PDFs
  work too). The app reads it itself.
- **Import Photo:** read a photo, screenshot, passbook page or handwritten list.
  This sends the image to Google Gemini and needs your own API key. You can
  remove the key from the account page.
- **Review first:** choose which rows to add. Likely duplicates are marked.
- **Export and import:** download all entries as CSV or JSON from the account
  page. Import a CSV or JSON backup back in. Rows already in your history are
  skipped.

### Account and settings

- **Accounts:** sign up and log in. Each account sees only its own data.
  Passwords are stored hashed.
- **Preferences:** pick your currency (₹, $, €, £, ¥, ₩, A$, C$, R$) and
  whether the week starts on Monday or Sunday.
- **Password change** and **account deletion** (with password check) on the
  account page.
- **Theme:** light mode uses a soft white-blue gradient and dark mode uses a
  black-purple gradient. Both have slow moving wave lines in the background.
  The switch is in the header, and your choice is remembered.

### Safety

- Forms carry a one-time token to block cross-site form posts.
- Session cookies are HTTP-only and same-site. Set `COOKIE_SECURE=1` when you
  serve the app over HTTPS.
- Five wrong passwords lock a login for five minutes.

## Setup

You need Python 3.10 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
```

The packages are Flask, gunicorn, pypdf and cryptography.

## Run

```bash
python app.py
```

Then open `http://127.0.0.1:5000` and create an account.

To use another port, set it when you start the app:

```bash
flask --app app run --port 3000
```

## Project layout

```
app.py            routes, data and import logic
templates/        Jinja HTML pages
static/           style.css and app.js
tests/            unit tests
```

## Import

Tap **Import PDF** or **Import Photo** on the home page.

- **PDF statements** are read by the app. Bank layouts differ, so check the
  rows before you add them.
- **Photos** are sent to Google Gemini and need your own Gemini API key
  (from Google AI Studio). The key is asked once for each account.
  Crop out names, account numbers and balances before you upload.

## Data

Data is saved in the `data/` folder, one folder per account. Set `DATA_DIR`
to use another location. Set `SECRET_KEY` to a long random value so logins
survive a restart. A Gemini key, if added, is stored as plain text in the
account folder.

## Hosting

```bash
gunicorn app:app
```

Use HTTPS, set `SECRET_KEY` and `COOKIE_SECURE=1`, and pick a host with a
permanent disk. Without a permanent disk, data is lost on restart. Anyone
with the link can sign up. There is no email password reset; a logged-in user
can change their password from the account page.

## Tests

```bash
python -m unittest discover -s tests
```

## License

MIT
