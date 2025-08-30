import os, base64, tempfile
from typing import Dict, Any
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from dotenv import load_dotenv

import google.generativeai as genai
from elevenlabs.client import ElevenLabs
from elevenlabs.core.api_error import ApiError
from faster_whisper import WhisperModel

from hotel_kb import intro_message, answer_from_kb, kb_as_text
from booking_flow import BookingState, start as flow_start, handle as flow_handle, reset_state

# ---- env & init ----
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE = os.getenv("ELEVENLABS_VOICE", "Rachel")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID")
ELEVENLABS_TTS_MODEL = os.getenv("ELEVENLABS_TTS_MODEL", "eleven_multilingual_v2")
ELEVENLABS_TTS_FORMAT = os.getenv("ELEVENLABS_TTS_FORMAT", "mp3_44100_128")
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "tiny")

assert GEMINI_API_KEY and ELEVENLABS_API_KEY

whisper = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
genai.configure(api_key=GEMINI_API_KEY)
llm = genai.GenerativeModel("gemini-1.5-flash")
eleven = ElevenLabs(api_key=ELEVENLABS_API_KEY)

SYSTEM_PROMPT = (
    "You are a concise, friendly pre-booking concierge for Snore & Snooze. "
    "Prefer short spoken replies. Use gentle pauses and short sentences."
)

# ---- app & CORS ----
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=".*",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---- TTS helper (keep your earlier speed/style settings if you added them) ----
def tts_bytes(text: str) -> bytes:
    try:
        if ELEVENLABS_VOICE_ID:
            audio = eleven.text_to_speech.convert(
                voice_id=ELEVENLABS_VOICE_ID,
                model_id=ELEVENLABS_TTS_MODEL,
                text=text,
                output_format=ELEVENLABS_TTS_FORMAT,
                # pass voice_settings here if you tuned them earlier
            )
            return audio if isinstance(audio, (bytes, bytearray)) else b"".join(audio)
        else:
            audio = eleven.generate(text=text, voice=ELEVENLABS_VOICE, model=ELEVENLABS_TTS_MODEL)
            return audio if isinstance(audio, (bytes, bytearray)) else b"".join(audio)
    except ApiError as e:
        raise HTTPException(status_code=502, detail=f"ElevenLabs error: {e}")

# ---- Simple RAG fallback with hotel KB ----
def gemini_reply_with_kb(user_text: str) -> str:
    prompt = (
        f"{SYSTEM_PROMPT}\n"
        "Answer using the hotel data below. If not covered, say you don’t know.\n\n"
        f"{kb_as_text()}\n\n"
        f"User: {user_text}\nAssistant:"
    )
    try:
        resp = llm.generate_content(prompt)
        return (resp.text or "Sorry, I don’t know that yet.").strip()
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Gemini error: {e}")

# ---- Booking state (single-session demo) ----
STATE = BookingState()

def hotel_or_booking_reply(user_text: str) -> str:
    u = user_text.lower()
    # Start flow if user says reservation/book/etc.
    if any(k in u for k in ["reservation", "book", "booking", "room booking", "room reservation"]):
        if STATE.step == "idle":
            return flow_start(STATE)
        # already in flow; continue below
    # Continue flow if active
    if STATE.step != "idle":
        return flow_handle(STATE, user_text)
    # Small-talk hello → intro
    if any(k in u for k in ["hello", "hi", "good morning", "good afternoon", "good evening"]):
        return intro_message()
    # KB quick answer
    quick = answer_from_kb(user_text)
    if quick:
        return quick
    # Fallback to LLM w/KB
    return gemini_reply_with_kb(user_text)

# ---- models ----
class TextIn(BaseModel):
    text: str

# ---- routes ----
@app.get("/healthz")
def healthz():
    return {"ok": True, "step": STATE.step}

@app.post("/reset_session")
def reset_session():
    reset_state(STATE)
    return {"ok": True}

@app.get("/intro")
def intro():
    text = intro_message()
    audio = tts_bytes(text)
    return {"reply_text": text, "audio_b64": base64.b64encode(audio).decode("ascii"), "mime": "audio/mpeg"}

@app.post("/text_chat")
async def text_chat(body: TextIn):
    reply = hotel_or_booking_reply(body.text)
    audio = tts_bytes(reply)
    return {
        "transcript": body.text,
        "reply_text": reply,
        "audio_b64": base64.b64encode(audio).decode("ascii"),
        "mime": "audio/mpeg",
        "step": STATE.step,
    }

@app.post("/voice_chat")
async def voice_chat(audio: UploadFile = File(...)):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        data = await audio.read()
        f.write(data)
        wav_path = f.name
    try:
        # VAD off for reliability in your setup
        segments, _ = whisper.transcribe(wav_path, vad_filter=False)
        transcript = " ".join(seg.text for seg in segments).strip()
    finally:
        try: os.remove(wav_path)
        except Exception: pass

    if not transcript:
        return JSONResponse({"error": "empty transcript"}, status_code=400)

    reply = hotel_or_booking_reply(transcript)
    tts = tts_bytes(reply)
    return {
        "transcript": transcript,
        "reply_text": reply,
        "audio_b64": base64.b64encode(tts).decode("ascii"),
        "mime": "audio/mpeg",
        "step": STATE.step,
    }
