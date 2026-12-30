# Community Voting & Polling App

Under construction. So far: sign-up, login, logout, rate limits, safe settings and
security headers. There are no polls yet.

## Setup on Windows (cmd.exe)

    py -m venv .venv
    .venv\Scripts\activate
    py -m pip install -r requirements-dev.txt
    createuser -U postgres -h localhost --createdb --pwprompt voting
    createdb -U postgres -h localhost -O voting voting
    py make_env.py
    py manage.py migrate
    py manage.py runserver

`createuser` and `createdb` are in PostgreSQL's `bin` folder.

## Setup on Linux

The same steps with `python3 -m venv .venv`, `source .venv/bin/activate` and `python3`.

## Tests

    py manage.py test

## Rate limits

- Login: 5 tries per 15 minutes for one address and username, and 30 for one address.
- Sign-up: 5 tries per hour for one address.

Every try counts, including successful ones. People who share an address share these limits.
The address is `REMOTE_ADDR`: behind a proxy, all visitors would look like one address, so
proxy support must be added before deploying that way. Records older than 24 hours are
deleted when the next try is counted.

## Settings

The app does not start without `SECRET_KEY` (50 or more random characters), `DATABASE_URL`
(PostgreSQL) and `ALLOWED_HOSTS`. `DEBUG` is off unless it is exactly `True`. With `DEBUG` off,
HTTPS redirect, secure cookies and HSTS are on. Production deployment is not ready yet.
