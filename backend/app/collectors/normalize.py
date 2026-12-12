"""Pure normalisation helpers (no I/O): easy to unit-test."""

import hashlib
import html
import re
import unicodedata
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from app.core.time import to_utc

_WS = re.compile(r"\s+")
_TRACKING_PARAMS = re.compile(r"^(utm_\w+|fbclid|gclid|yclid|mc_cid|mc_eid|ref|igshid)$", re.I)

# Georgian Mkhedruli (U+10D0-10FF), Asomtavruli/Nuskhuri (U+10A0-10CF), Mtavruli (U+1C90-1CBF)
_GEORGIAN = re.compile(r"[Ⴀ-ჿᲐ-Ჿ]")
_LATIN = re.compile(r"[A-Za-z]")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")


def clean_text(value: str | None) -> str:
    """Strip HTML tags, decode entities, normalise Unicode and whitespace."""
    if not value:
        return ""
    if "<" in value and ">" in value:
        value = BeautifulSoup(value, "lxml").get_text(" ")
    value = html.unescape(value)
    value = unicodedata.normalize("NFC", value).replace("\xa0", " ")
    return _WS.sub(" ", value).strip()


def truncate(text: str, limit: int) -> str:
    """Cut at a word boundary and add an ellipsis when shortened."""
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    if " " in cut[limit // 2 :]:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,.;:-–") + "…"


def canonicalize_url(url: str) -> str:
    """Canonical form used for de-duplication.

    https + lowercase host without 'www.', no fragment, no tracking params,
    sorted query, no trailing slash (except root).
    """
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    if parts.port and parts.port not in (80, 443):
        host = f"{host}:{parts.port}"
    query = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not _TRACKING_PARAMS.match(k)
    )
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if len(path) > 1:
        path = path.rstrip("/")
    return urlunsplit(("https", host, path, urlencode(query), ""))


def content_hash(title: str, published_at: datetime, text: str = "") -> str:
    """SHA-256 fingerprint of the normalised content.

    Catches the same story re-published under a different URL. The publication
    date is part of the key so recurring titles (e.g. a daily "press review")
    on different days are not treated as duplicates.
    """
    norm_title = _WS.sub(" ", clean_text(title).casefold())
    norm_text = _WS.sub(" ", clean_text(text).casefold())[:200]
    key = f"{norm_title}|{published_at.date().isoformat()}|{norm_text}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def detect_language(text: str) -> str:
    """Rule-based script detection (NOT an AI model): ka / en / ru / unknown."""
    ka = len(_GEORGIAN.findall(text))
    lat = len(_LATIN.findall(text))
    cyr = len(_CYRILLIC.findall(text))
    total = ka + lat + cyr
    if total == 0:
        return "unknown"
    if ka / total >= 0.3:
        return "ka"
    if cyr / total >= 0.5:
        return "ru"
    if lat / total >= 0.5:
        return "en"
    return "unknown"


# ---- date parsing -----------------------------------------------------------
_KA_MONTHS = {
    "იანვარი": 1,
    "თებერვალი": 2,
    "მარტი": 3,
    "აპრილი": 4,
    "მაისი": 5,
    "ივნისი": 6,
    "ივლისი": 7,
    "აგვისტო": 8,
    "სექტემბერი": 9,
    "ოქტომბერი": 10,
    "ნოემბერი": 11,
    "დეკემბერი": 12,
}
_EN_MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        start=1,
    )
}


def parse_datetime(value: str | None) -> datetime | None:
    """Parse the date formats used by our sources and return an aware UTC datetime.

    Supported: ISO-8601 (with/without offset), "2026-12-12 19:38:00",
    "21:38 - 12.12.2026", "12.12.2026 / 09:38", "10 December 2026",
    "10 დეკემბერი 2026".
    """
    if not value:
        return None
    value = clean_text(value)
    iso = value.replace("Z", "+00:00")
    # "2026-12-12T00:00+04:00" (no seconds) is valid for fromisoformat in 3.11+
    try:
        return to_utc(datetime.fromisoformat(iso))
    except ValueError:
        pass
    try:  # RFC 822 (RSS): "Tue, 08 Dec 2026 14:46:39 +0000"
        return to_utc(parsedate_to_datetime(value))
    except (TypeError, ValueError, IndexError):
        pass
    m = re.search(r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", value)
    if m:
        hh, mm, d, mo, y = map(int, m.groups())
        return to_utc(datetime(y, mo, d, hh, mm))
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})\s*/\s*(\d{1,2}):(\d{2})", value)
    if m:
        d, mo, y, hh, mm = map(int, m.groups())
        return to_utc(datetime(y, mo, d, hh, mm))
    m = re.search(r"(\d{1,2})\s+([^\s\d]+)\s+(\d{4})", value)
    if m:
        d, month_name, y = m.groups()
        month = _EN_MONTHS.get(month_name.lower()) or _KA_MONTHS.get(month_name)
        if month:
            return to_utc(datetime(int(y), month, int(d), 12, 0))  # date only: noon local
    return None
