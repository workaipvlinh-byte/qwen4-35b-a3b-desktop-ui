"""Tiny two-language helper. Every user-facing or model-facing string is written as L("vi text", "en text")."""

LANGS = ("en", "vi")
_cur = "en"


def set_lang(lang):
    global _cur
    _cur = lang if lang in LANGS else "en"
    return _cur


def get_lang():
    return _cur


def L(vi, en):
    return vi if _cur == "vi" else en
