"""
Package handler.py and claims.py into backend/lambda/lambda.zip for AWS Lambda.

Syncs ../claims.py into backend/lambda/claims.py first so there is one source of truth,
and excludes boto3 because the Python 3.12 Lambda runtime already provides it.
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

LAMBDA_DIR = Path(__file__).resolve().parent
PARENT_CLAIMS = LAMBDA_DIR.parent / "claims.py"
LOCAL_CLAIMS = LAMBDA_DIR / "claims.py"
HANDLER_FILE = LAMBDA_DIR / "handler.py"
URGENCY_FILE = LAMBDA_DIR / "urgency.py"
TRIP_FILE = LAMBDA_DIR / "trip.py"
ZIP_PATH = LAMBDA_DIR / "lambda.zip"


def build() -> Path:
    if PARENT_CLAIMS.exists():
        shutil.copy2(PARENT_CLAIMS, LOCAL_CLAIMS)

    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(HANDLER_FILE, arcname="handler.py")
        zf.write(LOCAL_CLAIMS, arcname="claims.py")
        zf.write(URGENCY_FILE, arcname="urgency.py")
        zf.write(TRIP_FILE, arcname="trip.py")

    size_kb = ZIP_PATH.stat().st_size / 1024
    print(f"[BUILD] Created {ZIP_PATH} ({size_kb:.1f} KB) with handler.py, claims.py, urgency.py, and trip.py")
    return ZIP_PATH


if __name__ == "__main__":
    build()
