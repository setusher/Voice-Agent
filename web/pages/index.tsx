import { useEffect, useRef, useState } from 'react';

const BACKEND = 'http://127.0.0.1:8000';

type ApiReply = {
  transcript?: string;
  reply_text?: string;
  audio_b64?: string;
  mime?: string;
  error?: string;
};

type Mic = { deviceId: string; label: string };

export default function Home() {
  const [recording, setRecording] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [reply, setReply] = useState('');
  const [level, setLevel] = useState(0);
  const [mics, setMics] = useState<Mic[]>([]);
  const [micId, setMicId] = useState<string | undefined>(undefined);
  const [srIn, setSrIn] = useState<number>(48000);

  const audioEl = useRef<HTMLAudioElement>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const bufferRef = useRef<Float32Array[]>([]);

  // enumerate mics after permission is granted
  useEffect(() => {
    (async () => {
      try {
        // ask for permission once to reveal labels
        await navigator.mediaDevices.getUserMedia({ audio: true });
        const devices = await navigator.mediaDevices.enumerateDevices();
        const micList = devices
          .filter((d) => d.kind === 'audioinput')
          .map((d) => ({ deviceId: d.deviceId, label: d.label || 'Microphone' }));
        setMics(micList);
        if (!micId && micList[0]) setMicId(micList[0].deviceId);
      } catch (e) {
        console.error('Mic permission error', e);
      }
    })();
  }, []);

  async function startRecording() {
    if (recording) return;
    bufferRef.current = [];
    setTranscript('');
    setReply('');

    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        deviceId: micId ? { exact: micId } : undefined,
        channelCount: 1,
        echoCancellation: false,
        noiseSuppression: false,
        autoGainControl: false
      }
    });

    const ctx = new (window.AudioContext || (window as any).webkitAudioContext)();
    setSrIn(ctx.sampleRate); // <- use the REAL input sample rate
    const source = ctx.createMediaStreamSource(stream);
    const proc = ctx.createScriptProcessor(4096, 1, 1);

    proc.onaudioprocess = (e) => {
      const input = e.inputBuffer.getChannelData(0);
      bufferRef.current.push(new Float32Array(input));
      // VU meter
      let max = 0;
      for (let i = 0; i < input.length; i++) {
        const v = Math.abs(input[i]);
        if (v > max) max = v;
      }
      setLevel(max);
    };

    source.connect(proc);
    proc.connect(ctx.destination);

    mediaStreamRef.current = stream;
    audioCtxRef.current = ctx;
    processorRef.current = proc;
    setRecording(true);
  }

  function stopRecording() {
    if (!recording) return;
    setRecording(false);
    processorRef.current?.disconnect();
    audioCtxRef.current?.close();
    mediaStreamRef.current?.getTracks().forEach((t) => t.stop());

    const float32 = mergeBuffers(bufferRef.current);
    if (float32.length < srIn * 0.2) {
      // <200ms — treat as empty
      setTranscript('(no speech)');
      setReply('');
      return;
    }
    const down = downsample(float32, srIn, 16000);
    normalize(down, 0.9); // boost a bit for VAD
    const wav = encodeWAV(down, 16000);
    void sendToBackend(wav);
  }

  function mergeBuffers(chunks: Float32Array[]): Float32Array {
    const len = chunks.reduce((a, b) => a + b.length, 0);
    const out = new Float32Array(len);
    let off = 0;
    for (const c of chunks) {
      out.set(c, off);
      off += c.length;
    }
    return out;
  }

  function downsample(input: Float32Array, srIn: number, srOut: number): Float32Array {
    if (srOut === srIn) return input;
    const ratio = srIn / srOut;
    const n = Math.floor(input.length / ratio);
    const out = new Float32Array(n);
    let pos = 0;
    for (let i = 0; i < n; i++) {
      const start = Math.floor(i * ratio);
      const end = Math.min(Math.floor((i + 1) * ratio), input.length);
      let sum = 0;
      for (let j = start; j < end; j++) sum += input[j];
      out[i] = sum / (end - start);
    }
    return out;
  }

  function normalize(buf: Float32Array, peak = 0.9) {
    let m = 0;
    for (let i = 0; i < buf.length; i++) m = Math.max(m, Math.abs(buf[i]));
    if (m > 0) {
      const g = peak / m;
      for (let i = 0; i < buf.length; i++) buf[i] *= g;
    }
  }

  function encodeWAV(samples: Float32Array, sampleRate: number): Blob {
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);

    writeString(view, 0, 'RIFF');
    view.setUint32(4, 36 + samples.length * 2, true);
    writeString(view, 8, 'WAVE');
    writeString(view, 12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeString(view, 36, 'data');
    view.setUint32(40, samples.length * 2, true);

    let offset = 44;
    for (let i = 0; i < samples.length; i++, offset += 2) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return new Blob([buffer], { type: 'audio/wav' }); // <-- use buffer, not view

    function writeString(view: DataView, offset: number, str: string) {
      for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
    }
  }

  async function sendToBackend(wav: Blob) {
    const fd = new FormData();
    fd.append('audio', wav, 'speech.wav');
    try {
      const res = await fetch(`${BACKEND}/voice_chat`, { method: 'POST', body: fd });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(`HTTP ${res.status} – ${text}`);
      }
      const json: ApiReply = await res.json();

      if (json.error || !json.audio_b64) {
        setTranscript(json.transcript ?? '(no speech)');
        setReply(json.error ?? '');
        return;
      }

      setTranscript(json.transcript ?? '');
      setReply(json.reply_text ?? '');

      const bytes = Uint8Array.from(atob(json.audio_b64), (c) => c.charCodeAt(0));
      const blob = new Blob([bytes], { type: json.mime ?? 'audio/mpeg' });
      const url = URL.createObjectURL(blob);
      if (audioEl.current) {
        audioEl.current.src = url;
        void audioEl.current.play();
      }
    } catch (err) {
      console.error(err);
      setTranscript('(request failed)');
      setReply(String(err));
    }
  }

  return (
    <main style={{ maxWidth: 720, margin: '2rem auto', fontFamily: 'system-ui, sans-serif' }}>
      <h1>🎤 Voice Agent </h1>
      <p>Hold the button, speak, and release. The reply will play back.</p>

      <div style={{ marginBottom: 12 }}>
        <label>
          Microphone:{' '}
          <select
            value={micId}
            onChange={(e) => setMicId(e.target.value)}
            style={{ padding: 6, borderRadius: 6 }}
          >
            {mics.map((m) => (
              <option key={m.deviceId} value={m.deviceId}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <span style={{ marginLeft: 8, color: '#64748b' }}>Input SR: {srIn} Hz</span>
      </div>

      <button
        onMouseDown={startRecording}
        onMouseUp={stopRecording}
        onTouchStart={(e) => {
          e.preventDefault();
          startRecording();
        }}
        onTouchEnd={(e) => {
          e.preventDefault();
          stopRecording();
        }}
        style={{
          padding: '1rem 1.5rem',
          borderRadius: 12,
          background: recording ? '#e11d48' : '#2563eb',
          color: 'white',
          border: 'none',
          fontSize: '1.1rem',
          cursor: 'pointer',
        }}
      >
        {recording ? 'Release to Send' : 'Hold to Talk'}
      </button>

      <div style={{ marginTop: 12, height: 6, background: '#eee', borderRadius: 4 }}>
        <div
          style={{
            width: `${Math.min(100, Math.round(level * 300))}%`,
            height: 6,
            background: '#22c55e',
            borderRadius: 4,
          }}
        />
      </div>

      <section style={{ marginTop: 24 }}>
        <h3>Transcript</h3>
        <div style={{ padding: '0.75rem 1rem', background: '#f8fafc', borderRadius: 8, minHeight: 60 }}>
          {transcript || <em>…</em>}
        </div>
      </section>

      <section style={{ marginTop: 16 }}>
        <h3>Assistant</h3>
        <div style={{ padding: '0.75rem 1rem', background: '#f1f5f9', borderRadius: 8, minHeight: 60 }}>
          {reply || <em>…</em>}
        </div>
      </section>

      <audio ref={audioEl} controls style={{ marginTop: 16, width: '100%' }} />
    </main>
  );
}
