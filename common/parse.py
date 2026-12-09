"""Normalizers that follow the brief's canonical forms. Exact decimals, never floats."""
import html
import re
from decimal import ROUND_HALF_UP, Decimal

NO_VALUE = {"", "-", "n/a", "null"}
CURRENCY_SYMBOLS = {"$": "USD", "£": "GBP", "€": "EUR", "¥": "JPY"}


def clean_text(text, collapse=True):
    """Decode HTML entities, fix mojibake, strip spaces/tabs/NBSP around the value.
    collapse: turn inner runs of spaces into one (names: titles, brands). Off for exact text like promo_text."""
    text = html.unescape(text).strip(" \t\u00a0")
    if not text.isascii() and all(ord(c) <= 0xFF for c in text):
        try:
            text = text.encode("latin-1").decode("utf-8")  # 'Ã©' -> 'é'
        except UnicodeDecodeError:
            pass  # not mojibake
    if collapse:
        text = re.sub(r"[ \t\u00a0]+", " ", text)
    return text.strip(" \t\u00a0")


def no_value(text):
    return text is None or clean_text(text).lower() in NO_VALUE


def to_decimal(text, whole_only=False):
    """'1,394.20' / '1.394,20' / '1 394,20' / '12,5' -> Decimal. A lone separator is a decimal point.
    whole_only (e.g. yen): every separator is a thousands separator."""
    s = re.sub(r"[^\d.,]", "", text)  # drops currency symbols, spaces, NBSP
    if whole_only:
        return Decimal(re.sub(r"\D", "", s))
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        group = "." if dec == "," else ","
        s = s.replace(group, "").replace(dec, ".")
    else:
        sep = "," if "," in s else "."
        if s.count(sep) > 1:  # repeated separator can only be grouping
            s = s.replace(sep, "")
        else:
            s = s.replace(",", ".")
    return Decimal(s)


def round_half_up(d):
    return int(d.to_integral_value(ROUND_HALF_UP))


def price_to_minor(text):
    """'$1,394.20' -> ('USD', 139420); '¥1,234' -> ('JPY', 1234). Unknown symbol raises."""
    symbol = next((s for s in CURRENCY_SYMBOLS if s in text), None)
    if symbol is None:
        raise ValueError(f"unknown currency in price {text!r}")
    currency = CURRENCY_SYMBOLS[symbol]
    if currency == "JPY":
        return currency, round_half_up(to_decimal(text, whole_only=True))
    return currency, round_half_up(to_decimal(text) * 100)


def rating_tenths(text):
    """'1.5' -> 15"""
    return round_half_up(to_decimal(text) * 10)
