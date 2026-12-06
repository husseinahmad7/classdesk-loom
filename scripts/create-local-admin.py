"""Generate a one-time loopback administrator password and a private verifier."""
import hashlib
import os
import secrets
import sys
from pathlib import Path

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 scripts/create-local-admin.py NEW_VERIFIER_FILE")
    output = Path(sys.argv[1])
    password = secrets.token_urlsafe(32)
    digest = hashlib.sha256(("loom_salt_" + password).encode("ascii")).hexdigest()
    # Require the operator's terminal before creating a credential; do not
    # include the password in process arguments, environment, or stdout.
    try:
        with open("/dev/tty", "w", encoding="utf-8") as tty:
            fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as file:
                file.write(digest + "\n")
            tty.write("Save this temporary local Administrator password now:\n" + password + "\n")
    except OSError as error:
        sys.exit(f"Could not create a new private verifier using a controlling terminal: {error}")
    print("Saved the verifier; no plaintext password was written to the file.")
