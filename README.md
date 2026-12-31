# Community Voting & Polling App

Django 5.2, Django templates, HTMX and PostgreSQL.

## Features

- Sign up and log in with a username and password (no email).
- Logged-in users create polls: pick one, pick several, or rank all options (2 to 10 options).
- Voting is open to anyone with the link, or to logged-in users only.
- There is no public list of polls. Anyone who has a poll's link can open it.
- Results refresh every 3 seconds. While a poll is open, only the owner and people who voted
  see them. After it closes, everyone sees the saved final results. Who voted for what is
  never shown.
- A poll closes at its expiry time (Pakistan time) or when the owner closes it. It never
  reopens.
- After the first vote only the title can be edited. The owner can still close or delete.
- Each poll has an embed page for an `<iframe>`. While open it shows the options and a "Vote"
  link that opens a new tab; after closing it shows the results.
- Ranked polls use the Borda count: with N options, 1st place gets N points and last place
  gets 1. Equal totals are marked as a tie.

## Setup on Windows (cmd.exe)

You need Python 3.14 and PostgreSQL.

    py -m venv .venv
    .venv\Scripts\activate
    py -m pip install -r requirements-dev.txt
    createuser -U postgres -h localhost --createdb --pwprompt voting
    createdb -U postgres -h localhost -O voting voting
    py make_env.py
    py manage.py migrate
    py manage.py runserver

`createuser` and `createdb` are in PostgreSQL's `bin` folder. Then open
http://127.0.0.1:8000.

## Setup on Linux

The same steps with `python3 -m venv .venv`, `source .venv/bin/activate` and `python3`.

## Tests

    py manage.py test

One browser test is skipped unless asked for. To run it (Windows):

    py -m pip install -r requirements-browser.txt
    playwright install chromium
    set BROWSER_TEST=1
    py manage.py test tests.test_browser

On Linux use `playwright install --with-deps chromium` and
`BROWSER_TEST=1 python3 manage.py test tests.test_browser`.

## Settings

The app does not start without these:

- `SECRET_KEY`: 50 or more random characters.
- `DATABASE_URL`: a PostgreSQL address.
- `ALLOWED_HOSTS`: host names separated by commas, without `*`.

`CSRF_TRUSTED_ORIGINS` is optional. `DEBUG` is off unless it is exactly `True`. With `DEBUG`
off, HTTPS redirect, secure cookies and HSTS (including subdomains and preload) are on.
Use `DEBUG=True` only on your own computer.

## Docker

The server must speak HTTPS itself, because proxy support exists only for Vercel (see "Limits").
Put these in a file such as `.env.production` (never commit it): `SECRET_KEY`,
`DATABASE_URL` and `ALLOWED_HOSTS`. Inside a container `localhost` means the container
itself, so give the database's real host name. Put `cert.pem` and `key.pem` in a `certs`
folder. The container runs as a normal user, which must be able to read both files.

    docker build -t voting .
    docker run --rm --env-file .env.production voting python manage.py migrate
    docker run -p 443:8000 --env-file .env.production -v "%cd%\certs:/certs:ro" -e GUNICORN_CMD_ARGS="--certfile /certs/cert.pem --keyfile /certs/key.pem" voting

On Linux use `"$(pwd)/certs:/certs:ro"`.

## Rate limits

- Login: 5 tries per 15 minutes for one address and username, and 30 for one address.
- Sign-up: 5 tries per hour for one address.
- Voting: 60 tries per hour for one address on one poll.
- New polls: 10 tries per hour for one user.

Every try counts, including successful ones. People who share an address share these limits.
Records older than 24 hours are deleted when the next try is counted.

## How a vote is protected from races

Votes, edits, closing and deleting first lock the poll row with `select_for_update`, so they
happen one at a time. A database constraint also allows only one ballot per voter per poll.
Other choices:

- Constraint only: stops double votes, but a vote could slip in while the poll is closing.
- Advisory lock (used here for rate limits): works, but every piece of code that writes must
  remember to take it.

## Limits

- Anonymous voting is one vote per browser cookie. Clearing cookies, using a private window
  or a script allows more votes. The rate limit only slows this.
- Proxy headers are trusted only on Vercel. Behind any other proxy, all visitors would share
  the rate limits, and a proxy that ends HTTPS would cause a redirect loop.
- The vote form does not update itself when a poll closes while the page is open. A late
  vote is refused.
- Django admin is not enabled. There are no password reset or account deletion pages.
