"""Makes the line for .env that holds your dashboard password (only needed for PUBLIC_LOGIN=1).

    docker compose run --rm --no-deps pi-dash python -m pidash.passwd

The password is typed hidden and never printed or stored: only a one-way hash is shown."""

import sys
from getpass import getpass

from . import auth


def main() -> None:
    pw = getpass(
        f"New dashboard password ({auth.MIN_LENGTH}+ characters, a long random one is best): "
    )
    if len(pw) < auth.MIN_LENGTH:
        sys.exit(f"Too short: use at least {auth.MIN_LENGTH} characters.")
    if getpass("Type it again: ") != pw:
        sys.exit("The two did not match. Nothing was made.")
    print("\nPut this line in .env (replace any older DASH_PASSWORD_HASH line):\n")
    print(f"DASH_PASSWORD_HASH={auth.hash_password(pw)}\n")


if __name__ == "__main__":
    main()
