# Community Voting & Polling App

Under construction. So far: safe settings, security headers and the user model.
There is no sign-up, login or poll yet.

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

## Settings

The app does not start without `SECRET_KEY` (50 or more random characters), `DATABASE_URL`
(PostgreSQL) and `ALLOWED_HOSTS`. `DEBUG` is off unless it is exactly `True`. With `DEBUG` off,
HTTPS redirect, secure cookies and HSTS are on. Production deployment is not ready yet.
