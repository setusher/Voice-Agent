import os
"""Run local ASR with faster-whisper. Returns transcript string."""
# Write to a temporary WAV (Whisper accepts paths; this is the most reliable)
tmp_path = "_tmp_in.wav"
sf.write(tmp_path, audio, SAMPLE_RATE)
segments, info = whisper_model.transcribe(tmp_path, vad_filter=True)
text_parts = [seg.text for seg in segments]
return (" ".join(text_parts)).strip()

###############################################
# 3) LLM (Gemini)
###############################################

chat_history = [
{"role": "user", "parts": system_prompt},
]

def ask_gemini(user_text: str) -> str:
# Simple single-turn send; you can persist full history if you like
prompt = f"{system_prompt}\n\nUser: {user_text}\nAssistant:"
resp = llm.generate_content(prompt)
return (resp.text or "(no response)").strip()

###############################################
# 4) ElevenLabs TTS
###############################################

def speak(text: str):
if not text:
return
print(f"🗣️ Speaking ({VOICE}):", text)
audio = eleven.generate(
text=text,
voice=VOICE,
model=TTS_MODEL,
)
# audio is bytes; play() handles decoding & playback
play(audio)

###############################################
# 5) Main loop
###############################################

def main():
print("\nReady! Press Ctrl+C to exit.\n")
while True:
try:
# Tip: for hands-free, replace with a VAD-based recorder.
inp = input("Press ↩︎ (Enter) to speak, or type a message: ").strip()
if inp:
user_text = inp
else:
audio = record_blocking(6.0)
user_text = transcribe(audio)
print("👤 You:", user_text)
if not user_text:
continue

reply = ask_gemini(user_text)
print("🤖 Assistant:", reply)
speak(reply)
except KeyboardInterrupt:
print("\nBye! 👋")
break
except Exception as e:
print("Error:", e, file=sys.stderr)
time.sleep(0.5)

if __name__ == "__main__":
main()