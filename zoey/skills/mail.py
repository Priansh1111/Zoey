"""Email and message drafts.

Reading and sending email needs a one-time setup: python -m zoey.setup_email
The password stays in Windows Credential Manager, never in a file.
"""

import email
import email.policy
import imaplib
import re
import smtplib
import webbrowser
from email.message import EmailMessage
from urllib.parse import quote

import win32cred
import win32crypt  # noqa: F401  (win32cred needs it loaded for some account types)

from .. import knowledge
from ..config import Store
from ..matching import best_name
from ..registry import SkillError, skill

CREDENTIAL = "Zoey email"
contacts = Store("contacts", dict)

SUBJECT_AND_BODY = {
    "type": "object",
    "properties": {"subject": {"type": "string"}, "body": {"type": "string"}},
    "required": ["subject", "body"],
}


def account():
    """Return (address, password, servers), or None before setup."""
    servers = knowledge.settings.load().get("email")
    if not servers:
        return None
    try:
        saved = win32cred.CredRead(CREDENTIAL, win32cred.CRED_TYPE_GENERIC)
    except win32cred.error:
        return None
    return saved["UserName"], saved["CredentialBlob"].decode("utf-16-le"), servers


def recent_mail(count=5, unread=True):
    """Return [(sender, subject, text)], newest first, without marking anything read."""
    details = account()
    if not details:
        raise SkillError("Email isn't set up yet. Run setup email from the Zoey folder first.")
    address, password, servers = details
    try:
        with imaplib.IMAP4_SSL(servers["imap"], timeout=20) as box:
            box.login(address, password)
            box.select("INBOX", readonly=True)
            _, found = box.search(None, "UNSEEN" if unread else "ALL")
            messages = []
            for number in reversed(found[0].split()[-count:]):
                _, data = box.fetch(number, "(BODY.PEEK[])")
                message = email.message_from_bytes(data[0][1], policy=email.policy.default)
                body = message.get_body(("plain",))
                sender = re.sub(r"\s*<.*?>", "", str(message["From"])).strip('" ')
                messages.append((sender, str(message["Subject"]), body.get_content() if body else ""))
            return messages
    except (imaplib.IMAP4.error, OSError):
        raise SkillError("I couldn't get into your email.") from None


@skill("Email and messages", r"(?:read|check|show|do i have(?: any)?)(?: me)?(?: my)?(?: new| unread| latest)? e?mails?")
def read_email(zoey):
    """Say who sent the newest unread emails and what they're about."""
    messages = recent_mail()
    if not messages:
        return "You have no unread email."
    return f"You have {len(messages)} recent unread. " + " ".join(
        f"{sender}: {subject}." for sender, subject, _ in messages
    )


@skill("Email and messages", r"summari[sz]e (?:my )?(?:new |unread |latest )?e?mails?")
def summarise_email(zoey):
    """Summarise the newest unread emails."""
    messages = recent_mail()
    if not messages:
        return "You have no unread email."
    text = "\n\n".join(f"From {s}. Subject: {t}.\n{b[:1500]}" for s, t, b in messages)
    return zoey.write("Summarise these emails for listening, one short sentence each. Mention anything urgent first.", text)


def find_contact(zoey, name, kind):
    """Look up an email address or phone number, asking for it the first time."""
    if kind == "email" and "@" in name:
        return name
    known = contacts.load()
    match = best_name(name, [n for n, details in known.items() if kind in details])
    if match:
        return known[match][kind]
    label = "email address" if kind == "email" else "phone number, with the country code"
    value = zoey.ask(f"I don't have {name}'s {label}. Please type it in my window.").replace(" ", "")
    valid = r"[^@\s]+@[^@\s]+\.\w+" if kind == "email" else r"\+?\d{8,15}"
    if not re.fullmatch(valid, value):
        raise SkillError(f"That doesn't look like a valid {label.split(',')[0]}.")
    contacts.update(lambda all_: all_.setdefault(name.title(), {}).update({kind: value}))
    return value


@skill(
    "Email and messages",
    r"(?:send (?:an )?email to|e?mail|write (?:an )?email to) (?P<to>.+?) (?:saying|that says|telling (?:him|her|them)|to say|about|that) (?P<message>.+)",
    asks_first=True,
    whole=True,
)
def send_email(zoey, to, message):
    """Write an email from a short description and send it after checking with the user."""
    address = find_contact(zoey, to, "email")
    draft = zoey.write(
        f"Write a short, polite email to {to} that says: {message}. Don't invent facts, and don't "
        "use placeholders in brackets.", schema=SUBJECT_AND_BODY,
    )
    details = account()
    if not details:
        webbrowser.open(f"mailto:{quote(address)}?subject={quote(draft['subject'])}&body={quote(draft['body'])}")
        return "I've opened a draft in your mail app. Check it and press send."
    zoey.confirm(f"To {address}. Subject: {draft['subject']}. {draft['body']} Shall I send it?")
    sender, password, servers = details
    outgoing = EmailMessage()
    outgoing["From"], outgoing["To"], outgoing["Subject"] = sender, address, draft["subject"]
    outgoing.set_content(draft["body"])
    try:
        with smtplib.SMTP_SSL(servers["smtp"], timeout=20) as server:
            server.login(sender, password)
            server.send_message(outgoing)
    except (smtplib.SMTPException, OSError):
        raise SkillError("I couldn't send it.") from None
    return "Sent."


@skill(
    "Email and messages",
    r"(?:message|text|whatsapp|send (?:a )?(?:whatsapp )?message to) (?P<to>.+?) (?:saying|that says|to say|that) (?P<message>.+)",
    whole=True,
)
def draft_message(zoey, to, message):
    """Prepare a WhatsApp message to someone. The user presses send."""
    number = find_contact(zoey, to, "phone").lstrip("+")
    webbrowser.open(f"https://web.whatsapp.com/send?phone={number}&text={quote(message)}")
    return "The message is ready in WhatsApp. Check it and press send."
