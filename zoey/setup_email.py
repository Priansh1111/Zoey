"""Connect your email: python -m zoey.setup_email

Use an app password, not your main password. Gmail makes one at
https://myaccount.google.com/apppasswords
"""

import getpass
import imaplib

import win32cred

from . import knowledge
from .skills.mail import CREDENTIAL

SERVERS = {
    "gmail.com": ("imap.gmail.com", "smtp.gmail.com"),
    "yahoo.com": ("imap.mail.yahoo.com", "smtp.mail.yahoo.com"),
    "icloud.com": ("imap.mail.me.com", "smtp.mail.me.com"),
}


def main():
    address = input("Email address: ").strip()
    domain = address.rpartition("@")[2].lower()
    imap, smtp = SERVERS.get(domain) or (
        input("IMAP server: ").strip(), input("SMTP server (SSL, port 465): ").strip()
    )
    password = getpass.getpass("App password (nothing shows as you type): ").replace(" ", "")
    try:
        with imaplib.IMAP4_SSL(imap, timeout=20) as box:
            box.login(address, password)
    except (imaplib.IMAP4.error, OSError) as error:
        print(f"Couldn't sign in: {error}")
        return
    win32cred.CredWrite({
        "Type": win32cred.CRED_TYPE_GENERIC, "TargetName": CREDENTIAL, "UserName": address,
        "CredentialBlob": password, "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
    })
    knowledge.settings.update(lambda s: s.update(email={"imap": imap, "smtp": smtp}))
    print("Done. Try saying: read my email.")


if __name__ == "__main__":
    main()
