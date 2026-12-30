"""
create_user.py — CivicGuard AI User Provisioning CLI
====================================================
Safely creates or updates user accounts in config/users.db without any
hardcoded or default passwords in code or git.

Examples:
    .venv\\Scripts\\python.exe create_user.py
    .venv\\Scripts\\python.exe create_user.py --username admin --role admin
    .venv\\Scripts\\python.exe create_user.py --username viewer1 --role operator
    .venv\\Scripts\\python.exe create_user.py --username admin --reset-password
"""

import argparse
import getpass
import sys

from backend import auth


def _prompt_password(confirm: bool = True) -> str:
    while True:
        pw = getpass.getpass("Password (min 8 chars): ")
        err = auth.validate_password(pw)
        if err:
            print(f"[ERROR] {err}")
            continue
        if confirm:
            pw2 = getpass.getpass("Confirm password: ")
            if pw != pw2:
                print("[ERROR] Passwords do not match. Try again.")
                continue
        return pw


def main():
    parser = argparse.ArgumentParser(description="Create or manage CivicGuard AI user accounts.")
    parser.add_argument("--username", help="Account username (3-32 chars: a-z, 0-9, _, ., -)")
    parser.add_argument("--role", choices=["admin", "operator"], help="Account role")
    parser.add_argument("--reset-password", action="store_true", help="Reset password for an existing user")
    args = parser.parse_args()

    auth.init_auth_db()

    username = args.username
    if not username:
        username = input("Username: ").strip()

    norm, err = auth.validate_username(username)
    if err:
        print(f"[ERROR] {err}")
        sys.exit(1)

    if args.reset_password:
        existing = auth.get_user_by_username(norm)
        if not existing:
            print(f"[ERROR] User '{norm}' does not exist.")
            sys.exit(1)
        pw = _prompt_password(confirm=True)
        ok, perr = auth.update_user_password(existing["id"], pw, actor="cli")
        if not ok:
            print(f"[ERROR] {perr}")
            sys.exit(1)
        auth.unlock_user_attempts(norm)
        print(f"[OK] Password updated and any lockout cleared for '{norm}'.")
        return

    role = args.role
    if not role:
        chosen = input("Role [admin/operator] (default: admin): ").strip().lower()
        role = chosen if chosen in ("admin", "operator") else ("admin" if not chosen else chosen)
    if role not in auth.VALID_ROLES:
        print(f"[ERROR] Invalid role '{role}'. Choose 'admin' or 'operator'.")
        sys.exit(1)

    pw = _prompt_password(confirm=True)
    user, cerr = auth.create_user(norm, pw, role=role)
    if cerr:
        print(f"[ERROR] {cerr}")
        sys.exit(1)

    print(f"[OK] Created {user['role']} user '{user['username']}' (id={user['id']}) in {auth.get_auth_db_path()}.")


if __name__ == "__main__":
    main()
