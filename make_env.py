"""Create the .env file for your own computer. Run once: py make_env.py"""

import getpass
import secrets
from pathlib import Path
from urllib.parse import quote

path = Path(__file__).resolve().parent / ".env"
if path.exists():
    raise SystemExit(".env already exists. Delete it first if you want a new one.")
password = getpass.getpass("Password of the database user 'voting' (stays hidden): ")
if not password:
    raise SystemExit("No password typed. Nothing was saved.")
path.write_text(
    f"SECRET_KEY={secrets.token_urlsafe(50)}\n"
    f"DATABASE_URL=postgresql://voting:{quote(password, safe='')}@localhost:5432/voting\n"
    "DEBUG=True\n"
    "ALLOWED_HOSTS=localhost,127.0.0.1\n",
    encoding="utf-8",
)
print("Saved .env. Never share this file and never commit it.")
