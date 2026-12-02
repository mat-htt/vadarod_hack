"""Offline dictation. Incoming signed 16-bit mono PCM is processed in memory."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from vosk import Model, KaldiRecognizer

model = Model("/speech/vosk-model-small-ru-0.22")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/api/dictation":
            self.send_error(404)
            return
        size = int(self.headers.get("Content-Length", 0))
        if not 0 < size <= 1920000 or size % 2:
            self.send_error(400)
            return
        decoder = KaldiRecognizer(model, 16000)
        audio = self.rfile.read(size)
        segments = []
        for offset in range(0, len(audio), 8000):
            if decoder.AcceptWaveform(audio[offset:offset+8000]):
                segments.append(json.loads(decoder.Result())["text"])
        segments.append(json.loads(decoder.FinalResult())["text"])
        body = json.dumps({"text":" ".join(filter(None, segments))}, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)


HTTPServer(("0.0.0.0", 8081), Handler).serve_forever()
