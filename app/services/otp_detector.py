import re
from html import unescape
from bs4 import BeautifulSoup

LABEL = re.compile(r"\b(?:otp|one[- ]time(?: password| code)?|verification|security|login|authentication|confirmation)\b", re.I)
CODE = re.compile(r"(?<![\w])([A-Z0-9]{4,8})(?![\w])", re.I)

def plain_text(text: str = "", html: list[str] | str | None = None) -> str:
    pieces = [text or ""]
    if isinstance(html, str): html = [html]
    for item in html or []:
        pieces.append(BeautifulSoup(unescape(item), "html.parser").get_text(" ", strip=True))
    return "\n".join(pieces)

def extract_otp(subject: str, body: str):
    lines = f"{subject or ''}\n{body or ''}".splitlines()
    for i, line in enumerate(lines):
        window = " ".join(lines[max(0, i-1):min(len(lines), i+2)])
        if not LABEL.search(window):
            continue
        for candidate in CODE.findall(window):
            # Alphabetic words like "code" and "login" are never codes.
            if candidate.isalpha():
                continue
            if candidate.isdigit() and len(candidate) not in (4, 5, 6, 7, 8):
                continue
            if candidate.isdigit() and re.fullmatch(r"(?:19|20)\d{2}", candidate):
                continue
            return candidate
    return None
