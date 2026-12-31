"""Make the townspeople's voice sounds: short non-word sounds for each mood (a laugh, a hello,
an "aww...", a "hmph!"), in a fixed set of voices.

    .venv/Scripts/python scripts/make_voices.py              # everything still missing
    .venv/Scripts/python scripts/make_voices.py --only w_young_a --redo

Voices: women and men, young (under 35), adult (35-59) and old (60+), two of each, so 12
voices. Every character uses one of them for good (app/voices.py picks it from the
"NN-year-old woman/man" in their appearance). Each voice says EMOTIONS once.

Gemini text-to-speech on Vertex AI (GCP_PROJECT), billed to the Google Cloud project. A sound
is about 70 audio tokens: all 144 together cost well under one US cent. The audio is trimmed
of silence, turned into 16 kHz mono WAV (no extra tools needed) and saved to
app/static/assets/voices/<voice>/<emotion>.wav, with voices.json listing what exists.
"""
from __future__ import annotations

import argparse
import array
import json
import os
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.voices import EMOTIONS, VOICES  # noqa: E402

OUT = ROOT / "app" / "static" / "assets" / "voices"
MODEL = "gemini-2.5-flash-preview-tts"

# what is said for each mood, and how
SAY = {
    "hello": ("warmly greeting a friend they are glad to see", "Oh, hey there!"),
    "laugh": ("laughing out loud, genuinely amused and happy", "Hahaha! Hahaha!"),
    "happy": ("delighted and excited", "Yay! Ooh, how lovely!"),
    "sad": ("sad and disappointed, voice dropping", "Aww... oh no..."),
    "angry": ("annoyed and grumpy, a short huff", "Hmph! Ugh."),
    "surprised": ("very surprised, a gasp", "Whoa! Really?!"),
    "think": ("thinking it over, slowly", "Hmm... let me see..."),
    "sigh": ("tired, a long sigh", "Haaah..."),
    "yawn": ("sleepy, yawning", "Hwaaah... mm."),
    "shy": ("shy and embarrassed, a nervous little giggle", "Um... eh-heh..."),
    "agree": ("agreeing, friendly", "Mm-hm! Sure."),
    "refuse": ("politely but firmly saying no", "Mm... no."),
    "question": ("puzzled, asking what they mean", "Huh? Eh?"),
    "chuckle": ("a short dry chuckle, amused but holding back", "Heh. Heh heh."),
    "giggle": ("a soft, bashful giggle", "Hehe... hehe~"),
    "cry": ("sobbing, very upset", "Waaah... *sniff*"),
}
AGE_WORDS = {"young": "in their twenties", "adult": "in their forties", "old": "in their seventies, an elderly voice"}


def client():
    from google import genai
    return genai.Client(vertexai=True, project=os.environ.get("GCP_PROJECT"), location="global")


def speak(c, voice: dict, emotion: str) -> bytes:
    from google.genai import types
    how, words = SAY[emotion]
    who = f"a {'woman' if voice['gender'] == 'woman' else 'man'} {AGE_WORDS[voice['age']]}"
    prompt = f"Say this as {who}, {how}. Only the words, no other sounds: {words}"
    r = c.models.generate_content(
        model=MODEL, contents=prompt,
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice["gemini"])))))
    return r.candidates[0].content.parts[0].inline_data.data       # 24 kHz 16-bit mono PCM


def tidy(pcm: bytes) -> array.array:
    """Trim the silence at both ends (keeping a little), then 24 kHz -> 16 kHz."""
    s = array.array("h", pcm)
    if sys.byteorder == "big":
        s.byteswap()
    loud = [i for i in range(0, len(s), 120) if max(abs(v) for v in s[i:i + 120]) > 700]
    if loud:
        a, b = max(0, loud[0] - 1200), min(len(s), loud[-1] + 120 + 2400)
        s = s[a:b]
    out = array.array("h")
    for j in range(len(s) * 2 // 3):              # 3 samples in -> 2 out, linear
        x = j * 1.5
        i = int(x)
        f = x - i
        nxt = s[i + 1] if i + 1 < len(s) else s[i]
        out.append(int(s[i] * (1 - f) + nxt * f))
    n = len(out)
    fade = min(320, n // 4)                        # no click at the ends
    for k in range(fade):
        out[k] = int(out[k] * k / fade)
        out[n - 1 - k] = int(out[n - 1 - k] * k / fade)
    return out


def save(path: Path, samples: array.array) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(samples.tobytes())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="voice ids")
    ap.add_argument("--emotions", nargs="*")
    ap.add_argument("--redo", action="store_true")
    a = ap.parse_args()
    c = client()
    made = 0
    for vid, v in VOICES.items():
        if a.only and vid not in a.only:
            continue
        for emo in EMOTIONS:
            if a.emotions and emo not in a.emotions:
                continue
            path = OUT / vid / f"{emo}.wav"
            if path.exists() and not a.redo:
                continue
            for attempt in range(4):
                try:
                    save(path, tidy(speak(c, v, emo)))
                    made += 1
                    time.sleep(1.5)                          # stay under the per-minute quota
                    print(f"{vid}/{emo}: {path.stat().st_size // 1024} KB", flush=True)
                    break
                except Exception as e:                        # rate limit, a blip
                    print(f"{vid}/{emo}: retry ({str(e)[:100]})", flush=True)
                    time.sleep(5 * (attempt + 1))
    have = {vid: sorted(p.stem for p in (OUT / vid).glob("*.wav")) for vid in VOICES if (OUT / vid).exists()}
    (OUT / "voices.json").write_text(json.dumps(have, indent=1), encoding="utf-8")
    print(f"made {made}; voices.json lists {sum(map(len, have.values()))} sounds")


if __name__ == "__main__":
    main()
