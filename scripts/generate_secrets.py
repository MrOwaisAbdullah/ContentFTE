"""Print every secret the Dokploy / local setup needs, ready to paste. Nothing is written to disk.

    uv run python scripts/generate_secrets.py            # asks for the console password (hidden)
    uv run python scripts/generate_secrets.py --name you # login name for CONSOLE_USERS (default: owner)
    uv run python scripts/generate_secrets.py --show     # type the password visibly (use if pasting does not work)

Run it ONCE and keep the output: SECRETS_KEY must be the same everywhere it is used (Dokploy, the GitHub secret and
your local .env), and a second run prints different values. Save SECRETS_KEY in a password manager; if it is lost,
every key saved in the console becomes unreadable.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import secrets
import sys


def build(name: str, password: str) -> dict:
    from cryptography.fernet import Fernet
    return {
        "SDK_MASTER_KEY": secrets.token_urlsafe(48),
        "SECRETS_KEY": Fernet.generate_key().decode(),
        "CONSOLE_SESSION_SECRET": secrets.token_urlsafe(48),
        "CONSOLE_USERS": json.dumps(
            [{"name": name, "role": "owner", "password": "sha256:" + hashlib.sha256(password.encode()).hexdigest()}],
            separators=(",", ":")),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", default="owner", help="console login name (default: owner)")
    ap.add_argument("--show", action="store_true", help="show the password as you type (pasting works)")
    args = ap.parse_args()
    ask = input if args.show else getpass.getpass
    note = "visible" if args.show else "hidden, nothing appears as you type; right-click may not paste"
    password = ask(f"Console password (12+ characters, {note}): ")
    if len(password) < 12:
        print(f"Got {len(password)} characters; use at least 12. "
              "Try again, or add --show to see what you type.", file=sys.stderr)
        return 1
    if not args.show and ask("Again: ") != password:
        print("The two passwords differ.", file=sys.stderr)
        return 1
    v = build(args.name, password)
    print("\n# --- Dokploy -> your Compose app -> Environment (add DATABASE_URL yourself) ---")
    for k in ("SDK_MASTER_KEY", "SECRETS_KEY", "CONSOLE_SESSION_SECRET", "CONSOLE_USERS"):
        print(f"{k}={v[k]}")
    print("\n# --- GitHub -> Settings -> Secrets and variables -> Actions: new secret SECRETS_KEY with the SAME value ---")
    print(f"SECRETS_KEY={v['SECRETS_KEY']}")
    print("\n# --- Local copy: add to the repo's .env (engine) ---")
    print(f"SDK_MASTER_KEY={v['SDK_MASTER_KEY']}")
    print(f"SECRETS_KEY={v['SECRETS_KEY']}")
    print("\n# --- Local copy: add to console/.env.local (console) ---")
    print(f"ENGINE_API_KEY={v['SDK_MASTER_KEY']}")
    print(f"SESSION_SECRET={v['CONSOLE_SESSION_SECRET']}")
    print(f"CONSOLE_USERS={v['CONSOLE_USERS']}")
    print("\nSave SECRETS_KEY in a password manager. Run this script only once.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
