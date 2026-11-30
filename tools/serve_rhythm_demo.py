"""Local HTTP server for AutoMusicXR Rhythm & Lyric Sync Demo with persistent user marks API."""
import functools
import http.server
import json
import socketserver
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent.parent / "local-media" / "rhythm-demo"
MARKS_FILE = DEMO_DIR / "user-marks.json"
PORT = 8765


class DemoHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        if self.path.split("?")[0] == "/api/marks":
            if MARKS_FILE.exists():
                payload = MARKS_FILE.read_bytes()
            else:
                payload = json.dumps({"marks": []}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        super().do_GET()

    def do_POST(self):
        if self.path.split("?")[0] == "/api/marks":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            try:
                parsed = json.loads(body.decode("utf-8"))
                marks = parsed.get("marks", [])
                # Normalize & sort by timestamp
                cleaned = sorted(
                    [
                        {
                            "t": round(float(m["t"]), 4),
                            "createdAt": m.get("createdAt", ""),
                            "source": m.get("source", "mouse"),
                        }
                        for m in marks
                        if isinstance(m, dict) and "t" in m
                    ],
                    key=lambda x: x["t"],
                )
                out = json.dumps({"count": len(cleaned), "marks": cleaned}, ensure_ascii=False, indent=2).encode("utf-8")
                MARKS_FILE.write_bytes(out)
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
            except Exception as e:
                err = json.dumps({"error": str(e)}).encode("utf-8")
                self.send_response(400)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
            return
        self.send_error(404)


def main():
    handler = functools.partial(DemoHandler, directory=str(DEMO_DIR))
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", PORT), handler) as httpd:
        url = f"http://127.0.0.1:{PORT}/"
        print(f"Serving AutoMusicXR Rhythm Demo + Marks API at {url} (dir={DEMO_DIR})", flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
