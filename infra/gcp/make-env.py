"""Print a production .env: provider settings from the local .env, fresh infrastructure secrets.

Usage: python3 make-env.py LOCAL_ENV GOOGLE_CLIENT_SECRET_JSON
"""

import json
import secrets
import sys

FRESH = ("JWT_SECRET", "POSTGRES_PASSWORD", "S3_ACCESS_KEY", "S3_SECRET_KEY")
REPLACED = (*FRESH, "ENVIRONMENT", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")

with open(sys.argv[1]) as handle:
    for line in handle.read().splitlines():
        if "=" in line and line.split("=", 1)[0].strip() not in REPLACED:
            print(line)

with open(sys.argv[2]) as handle:
    google = json.load(handle)["web"]

print("ENVIRONMENT=production")
for name in FRESH:
    # Hex keeps the database password safe inside DATABASE_URL.
    print(f"{name}={secrets.token_hex(24)}")
print(f"GOOGLE_CLIENT_ID={google['client_id']}")
print(f"GOOGLE_CLIENT_SECRET={google['client_secret']}")
