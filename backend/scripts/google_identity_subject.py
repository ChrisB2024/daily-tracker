"""Read the verified issuer and subject of the intended Google account locally."""

from __future__ import annotations

import argparse
import hmac
import logging
import secrets
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2 import id_token
from google_auth_oauthlib.flow import InstalledAppFlow
from requests import Session


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("desktop_client_json", type=Path)
    args = parser.parse_args()
    # The library logs callback request targets at INFO and exchange bodies at DEBUG.
    logging.disable(logging.CRITICAL)
    nonce = secrets.token_urlsafe(32)
    try:
        flow = InstalledAppFlow.from_client_secrets_file(
            str(args.desktop_client_json), ["openid"], autogenerate_code_verifier=True
        )
        if flow.client_type != "installed":
            raise ValueError("A Desktop app OAuth client is required")
        with flow.oauth2session:
            credentials = flow.run_local_server(
                host="127.0.0.1",
                port=0,
                timeout_seconds=180,
                authorization_prompt_message=None,
                prompt="select_account",
                access_type="online",
                nonce=nonce,
            )
        with Session() as transport:
            claims = id_token.verify_oauth2_token(
                credentials.id_token,
                Request(session=transport),
                audience=flow.client_config["client_id"],
            )
        received_nonce = claims.get("nonce")
        if not isinstance(received_nonce, str) or not hmac.compare_digest(
            received_nonce.encode(), nonce.encode()
        ):
            raise ValueError("Invalid nonce")
        issuer, subject = claims["iss"], claims["sub"]
        if not isinstance(subject, str) or not subject.isascii() or not subject.isdigit():
            raise ValueError("Invalid Google subject")
    except Exception:
        print("Google identity verification failed. Check the Desktop client and retry.")
        return 1
    print(f"AUTH_GOOGLE_ISSUER={issuer}")
    print(f"AUTH_GOOGLE_SUBJECT={subject}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
