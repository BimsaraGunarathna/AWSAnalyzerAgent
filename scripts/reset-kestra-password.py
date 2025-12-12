#!/usr/bin/env python3
"""
Reset Kestra admin password to a known value.
This generates the proper SHA-512 hash and updates the database.

Usage: python3 scripts/reset-kestra-password.py [new_password]
Default password: admin123
"""

import hashlib
import secrets
import json
import subprocess
import sys

def generate_password_hash(password: str, salt: str = None) -> tuple[str, str]:
    """Generate SHA-512 hash compatible with Kestra basic auth."""
    if salt is None:
        salt = secrets.token_hex(16)

    # Kestra uses SHA-512 with salt prepended
    salted_password = salt + password
    password_hash = hashlib.sha512(salted_password.encode('utf-8')).hexdigest()

    return salt, password_hash

def main():
    new_password = sys.argv[1] if len(sys.argv) > 1 else "admin123"
    username = "admin@cloudsentinel.local"

    print(f"=== Kestra Password Reset ===")
    print(f"Username: {username}")
    print(f"New password: {new_password}")
    print()

    # Generate password hash
    salt, password_hash = generate_password_hash(new_password)

    # Create the settings value
    settings_value = {
        "key": "kestra.server.basic-auth",
        "value": {
            "username": username,
            "password": password_hash,
            "salt": salt
        }
    }

    settings_json = json.dumps(settings_value).replace("'", "''")

    # SQL to upsert the settings
    sql = f"""
    INSERT INTO settings (key, value)
    VALUES ('kestra.server.basic-auth', '{settings_json}')
    ON CONFLICT (key)
    DO UPDATE SET value = EXCLUDED.value;
    """

    print("Updating database...")

    # Execute SQL via docker exec
    cmd = [
        "docker", "exec", "kestra-postgres",
        "psql", "-U", "kestra", "-d", "kestra",
        "-c", sql
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"ERROR: {result.stderr}")
            sys.exit(1)
        print("✓ Password updated successfully")
        print()
        print("Please restart Kestra to apply changes:")
        print("  docker-compose restart kestra")
        print()
        print("Then use these credentials for API access:")
        print(f"  Username: {username}")
        print(f"  Password: {new_password}")
        print()
        print("Or set environment variables:")
        print(f'  export KESTRA_USER="{username}"')
        print(f'  export KESTRA_PASSWORD="{new_password}"')
    except Exception as e:
        print(f"ERROR: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
