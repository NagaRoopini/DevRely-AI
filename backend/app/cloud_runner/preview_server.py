"""Serve compiled React and forward ONLY to this job's loopback FastAPI."""
import http.client
import http.server
import subprocess
import sys
import time
from pathlib import Path

OUT = Path("/tmp/devrely/preview")
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/bundle.js": ("bundle.js", "application/javascript"),
          "/bundle.css": ("bundle.css", "text/css"), "/bootstrap.js": ("bootstrap.js", "application/javascript")}
MAX = 2_000_000

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def write_data(self, status, data, mime="text/plain; charset=utf-8"):
        if len(data) > MAX:
            status, data, mime = 502, b"Preview response exceeds size limit", "text/plain"
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; font-src 'self' data:; form-action 'self'; base-uri 'none'; frame-src 'none'; object-src 'none'")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)
    def handle_request(self):
        path = self.path.split("?", 1)[0]
        if self.command in ("GET","HEAD") and path == "/__ready":
            return self.write_data(200, b"ready")
        if self.command in ("GET","HEAD") and path in STATIC:
            name,mime = STATIC[path]
            file = OUT / name
            if not file.is_file() or file.stat().st_size > MAX:
                return self.write_data(404, b"Preview asset unavailable")
            return self.write_data(200, file.read_bytes(), mime)
        if not self.path.startswith("/__api/"):
            return self.write_data(404, b"Preview route not found")
        target = "/" + self.path[len("/__api/"):]
        if target.startswith("//") or any(ord(c)<32 for c in target):
            return self.write_data(400,b"Invalid API path")
        try:
            n = int(self.headers.get("Content-Length","0"))
            if not 0 <= n <= 64000:
                return self.write_data(413,b"Request too large")
            body = self.rfile.read(n) if n else None
            conn = http.client.HTTPConnection("127.0.0.1",8000,timeout=8)
            try:
                conn.request(self.command,target,body=body,headers={"Content-Type":"application/json","Accept":"application/json"})
                result=conn.getresponse()
                # Never relay upstream redirect targets, cookies or executable HTML.
                mime="application/json" if result.getheader("Content-Type","").startswith("application/json") else "text/plain"
                self.write_data(result.status,result.read(MAX+1),mime)
            finally:
                conn.close()
        except Exception:
            self.write_data(502,b"Preview backend unavailable")
    do_GET=do_POST=do_PUT=do_PATCH=do_DELETE=do_HEAD=handle_request

def main():
    with open("/tmp/devrely/backend.log","wb") as log:
        server = subprocess.Popen([sys.executable,"-m","uvicorn","main:app","--app-dir","/tmp/devrely/source/backend",
                                   "--host","127.0.0.1","--port","8000","--no-access-log"],cwd="/tmp/devrely",stdout=log,stderr=subprocess.STDOUT)
        try:
            for _ in range(35):
                if server.poll() is not None:
                    raise RuntimeError("Backend exited during startup")
                try:
                    conn=http.client.HTTPConnection("127.0.0.1",8000,timeout=1)
                    conn.request("GET","/openapi.json")
                    ok=conn.getresponse().status==200
                    conn.close()
                    if ok: break
                except Exception:
                    pass
                time.sleep(.5)
            else: raise RuntimeError("Backend startup timed out")
            http.server.ThreadingHTTPServer(("0.0.0.0",3000),Handler).serve_forever()
        finally:
            if server.poll() is None:
                server.terminate()

if __name__=="__main__":
    main()
