# Expense Tracker

A colourful, phone-friendly expense tracker that runs in your browser.
Python and Flask.

## Install

From this folder:

```bash
python -m pip install -r requirements.txt
python app.py
```

Then open `http://127.0.0.1:5000` and create an account.
(On macOS/Linux the command may be `python3`.)

## Use

- **Sign up / log in:** each account sees only its own expenses.
- **Add:** item, amount, date, category and an optional bill (photo or PDF).
- **Edit or delete:** use the buttons on each slip.
- **Views:** All, Week, Month, or pick any date.
- **Heatmap:** the last 20 weeks. Tap a square to see that day's total.
- **Grid:** switch between swiping and a grid.
- **Theme:** use the switch for light or dark.
- **This month:** spending by category.
- **Monthly budget:** tap the total card to set it. A bar shows how much is used.
- **Bottom bar:** home, saved bills, search, budget alerts and account.
- **About:** tap About or the title to see what the app does and how data is handled.

## Import

Tap **Import PDF** or **Import photo** to add many payments at once. You choose which ones to save,
and likely duplicates are marked.

- **PDF statements** are read by the app itself, including password-protected
  ones. Layouts differ between banks, so check the results.
- **Photos** (screenshots, receipts, passbook pages) are read by Google Gemini
  and need your own API key. The photo is sent to Google, so crop out names,
  account numbers and balances.

## Data

Saved in the `data/` folder: one folder per account. Passwords are stored
hashed. A Gemini key, if added, is stored as plain text in your account folder.
Set `DATA_DIR` to use another location.

## Hosting

```bash
gunicorn app:app
```

Use HTTPS, set a long random `SECRET_KEY`, and pick a host with a permanent
disk, or your data is lost on restart. Anyone who has the link can sign up.
There is no password reset.

## Tests

```bash
python -m unittest discover -s tests
```

## License

MIT
