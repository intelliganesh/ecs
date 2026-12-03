"""Check SMTP connectivity and authentication without sending email."""

import argparse
import smtplib
import ssl
from pathlib import Path

from dotenv import dotenv_values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("env_file", type=Path)
    path = parser.parse_args().env_file

    try:
        with path.open(encoding="utf-8-sig") as stream:
            settings = dotenv_values(stream=stream, interpolate=False)
    except (OSError, UnicodeError) as exc:
        print(f"Cannot read {path}: {type(exc).__name__}")
        return 2

    required = ("MAIL_HOST", "MAIL_PORT", "MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_ENCRYPTION")
    missing = [key for key in required if not settings.get(key)]
    if missing:
        print("Missing settings:", ", ".join(missing))
        return 2

    encryption = settings["MAIL_ENCRYPTION"].lower()
    if encryption not in ("tls", "ssl"):
        print("MAIL_ENCRYPTION must be tls or ssl.")
        return 2
    try:
        port = int(settings["MAIL_PORT"])
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        print("MAIL_PORT must be an integer from 1 to 65535.")
        return 2

    host = settings["MAIL_HOST"]
    print(f"Checking {host}:{port} using {encryption.upper()} and {path}")
    context = ssl.create_default_context()
    try:
        connection = (
            smtplib.SMTP_SSL(host, port, timeout=10, context=context)
            if encryption == "ssl"
            else smtplib.SMTP(host, port, timeout=10)
        )
        with connection as client:
            if encryption == "tls":
                client.starttls(context=context)
            print("Secure SMTP connection established.")
            client.login(settings["MAIL_USERNAME"], settings["MAIL_PASSWORD"])
    except smtplib.SMTPAuthenticationError as exc:
        print(f"Authentication rejected (SMTP {exc.smtp_code}). No email sent.")
        return 1
    except (OSError, smtplib.SMTPException) as exc:
        print(f"SMTP check failed ({type(exc).__name__}). No email sent.")
        return 1

    print("Authentication accepted. No email sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
