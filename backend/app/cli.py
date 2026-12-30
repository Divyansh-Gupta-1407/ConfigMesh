"""Administration on the server itself: python -m app.cli --help

Whoever can run this already has the database password, so it asks for no login.
"""

import argparse
import getpass
import sys

from cryptography.fernet import Fernet
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import create_database_engine
from app.core.errors import ConflictError, NotFoundError
from app.core.schemas import Name
from app.modules.identity import users
from app.modules.identity.schemas import MIN_PASSWORD_LENGTH, Email, NewPassword


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-administrator", help="create a platform administrator")
    create.add_argument("email")
    create.add_argument("name")
    reset = commands.add_parser("reset-password", help="set the password of an existing user")
    reset.add_argument("email")
    commands.add_parser("new-key", help="print a key for CONFIGMESH_ENCRYPTION_KEYS")
    arguments = parser.parse_args()

    if arguments.command == "new-key":
        print(Fernet.generate_key().decode())
        return
    try:
        email = TypeAdapter(Email).validate_python(arguments.email)
        name = TypeAdapter(Name).validate_python(getattr(arguments, "name", "unused"))
    except ValidationError:
        raise SystemExit("The email or name is not valid") from None
    password = _read_password()

    engine = create_database_engine(get_settings())
    try:
        with Session(engine) as session, session.begin():
            if arguments.command == "create-administrator":
                user, _ = users.create_user(
                    session,
                    email=email,
                    display_name=name,
                    platform_administrator=True,
                    actor=None,
                )
            else:
                user = users.find_user(session, email)
            users.set_password(session, user, password, actor=None)
    except (ConflictError, NotFoundError) as error:
        raise SystemExit(str(error)) from None
    finally:
        engine.dispose()
    print(f"Done. {email} can log in.")


def _read_password() -> str:
    """Ask for it, so that it does not appear in the shell history or process list."""
    if sys.stdin.isatty():
        password = getpass.getpass(f"Password (at least {MIN_PASSWORD_LENGTH} characters): ")
        if getpass.getpass("Repeat it: ") != password:
            raise SystemExit("The passwords differ")
    else:
        password = sys.stdin.readline().rstrip("\n")
    try:
        return TypeAdapter(NewPassword).validate_python(password)
    except ValidationError:
        raise SystemExit(
            f"The password must have {MIN_PASSWORD_LENGTH} to 128 characters"
        ) from None


if __name__ == "__main__":
    main()
