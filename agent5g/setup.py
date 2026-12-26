"""Sets your password for Agent 5G. Run: python -m agent5g.setup"""

from getpass import getpass
from pathlib import Path

from .auth import hash_password

ENV = Path(__file__).parent.parent / ".env"


def save(path: Path, name: str, value: str) -> None:
    """Changes one line of .env and keeps all the others."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines = [line for line in lines if not line.startswith(f"{name}=")]
    path.write_text("\n".join([*lines, f"{name}={value}"]) + "\n", encoding="utf-8")


def main() -> None:
    print("This password is only for Agent 5G on this computer. You will not see it while you type.")
    while True:
        password = getpass("New password (8 or more characters): ")
        if len(password) < 8:
            print("Too short. Try again.")
        elif password != getpass("Type it again: "):
            print("They are not the same. Try again.")
        else:
            break
    # Only a scrambled form is saved. Nobody can turn it back into your password.
    save(ENV, "AGENT_PASSWORD_HASH", hash_password(password))
    print("Saved. Now start Agent 5G, or restart it if it is already running.")


if __name__ == "__main__":
    main()
