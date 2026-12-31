"""Which voice a townsperson has, and the moods it can sound.

A fixed set of 12 voices (women and men; young, adult, old; two of each), each with a short
sound for every mood in EMOTIONS (scripts/make_voices.py makes them with Gemini
text-to-speech; they live in app/static/assets/voices/<voice>/<emotion>.wav). Who gets which
voice follows from the character's appearance ("25-year-old woman, ..."): gender and age pick
the pair, the character's id picks one of the two. So a voice never changes, and a new
character needs nothing extra.
"""
from __future__ import annotations

import hashlib
import re

EMOTIONS = ("hello", "laugh", "chuckle", "giggle", "happy", "sad", "cry", "angry", "surprised",
            "question", "think", "sigh", "yawn", "shy", "agree", "refuse")

VOICES = {
    "w_young_a": {"gender": "woman", "age": "young", "gemini": "Leda"},
    "w_young_b": {"gender": "woman", "age": "young", "gemini": "Aoede"},
    "w_adult_a": {"gender": "woman", "age": "adult", "gemini": "Kore"},
    "w_adult_b": {"gender": "woman", "age": "adult", "gemini": "Sulafat"},
    "w_old_a": {"gender": "woman", "age": "old", "gemini": "Gacrux"},
    "w_old_b": {"gender": "woman", "age": "old", "gemini": "Vindemiatrix"},
    "m_young_a": {"gender": "man", "age": "young", "gemini": "Puck"},
    "m_young_b": {"gender": "man", "age": "young", "gemini": "Achird"},
    "m_adult_a": {"gender": "man", "age": "adult", "gemini": "Charon"},
    "m_adult_b": {"gender": "man", "age": "adult", "gemini": "Orus"},
    "m_old_a": {"gender": "man", "age": "old", "gemini": "Algenib"},
    "m_old_b": {"gender": "man", "age": "old", "gemini": "Schedar"},
}

_WHO = re.compile(r"(\d{1,3})[- ]year[- ]old\s+(woman|man|girl|boy|lady|gentleman)", re.I)


def who(appearance: str) -> tuple[str, int]:
    """(gender, age) from an appearance text; ("woman", 30) when it says nothing."""
    m = _WHO.search(appearance or "")
    if not m:
        g = "man" if re.search(r"\b(man|boy|beard|his)\b", appearance or "", re.I) else "woman"
        return g, 30
    g = m.group(2).lower()
    return ("man" if g in ("man", "boy", "gentleman") else "woman"), int(m.group(1))


def voice_for(npc_id: str, appearance: str) -> str:
    gender, age = who(appearance)
    band = "young" if age < 35 else "adult" if age < 60 else "old"
    pick = "ab"[hashlib.sha256(npc_id.encode()).digest()[0] % 2]
    return f"{gender[0]}_{band}_{pick}"
