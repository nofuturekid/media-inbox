"""Command line entry point."""

import argparse
import getpass

import uvicorn

from .app import create_app
from .config import Config, check_folders, load_config
from .db import Database
from .users import Users


def reset(config: Config, command: str, name: str) -> None:
    """Help somebody who locked themselves out."""
    db = Database(config.config_dir / "media-inbox.db")
    if command == "login-off":
        db.save_setting("login", "off")
        print("Sign-in is turned off.")
    else:
        users = Users(db)
        user = next((u for u in users.all() if u.name.lower() == name.lower()), None)
        if user is None:
            raise SystemExit(f"There is no user named {name}.")
        users.set_password(user.id, getpass.getpass("New password: "))
        print("The password is changed.")
    db.close()


def main() -> None:
    """Start the server or run a maintenance command."""
    parser = argparse.ArgumentParser(prog="media-inbox")
    parser.add_argument("--config-dir", help="folder with config.toml and the database")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="start the server (default)")
    commands.add_parser("login-off", help="turn sign-in off")
    commands.add_parser("set-password", help="set a new password").add_argument("name")
    args = parser.parse_args()
    config = load_config(args.config_dir)
    if args.command in ("login-off", "set-password"):
        reset(config, args.command, getattr(args, "name", ""))
        return
    check_folders(config)
    uvicorn.run(
        create_app(config),
        host=config.host,
        port=config.port,
        # Live event streams never end on their own.
        timeout_graceful_shutdown=2,
    )


if __name__ == "__main__":
    main()
