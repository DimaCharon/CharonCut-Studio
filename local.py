"""Optional local companion. Python 3.10+."""
import http.server, json, pathlib, re, shutil, subprocess, sys, tempfile
import urllib.request, urllib.error, urllib.parse, webbrowser

BASE = pathlib.Path(__file__).resolve().parent
HOST = '127.0.0.1:8765'
ORIGIN = 'http://' + HOST
STATIC = {'/app.js?v=2':'app.js','/reader.js':'reader.js','/':'index.html','/index.html':'index.html','/style.css':'style.css','/app.js':'app.js'}
def canonical(url):
    u = urllib.parse.urlsplit(url)
    if u.scheme != 'https' or u.hostname not in ('youtube.com','www.youtube.com','m.youtube.com','youtu.be','music.youtube.com'):
        raise ValueError()
    v = u.path.strip('/') if u.hostname == 'youtu.be' else urllib.parse.parse_qs(u.query).get('v',[''])[0]
    if u.path.startswith(('/shorts/','/live/','/embed/')):
        v = u.path.split('/')[2]
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', v):
        raise ValueError()
    return 'https://www.youtube.com/watch?v=' + v

class Handler(http.server.BaseHTTPRequestHandler):
    def send(self, code, payload, kind='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.headers.get('Host') != HOST or self.path not in STATIC:
            return self.send_error(404)
        f = BASE / STATIC[self.path]
        self.send(200, f.read_bytes(), {'.html':'text/html; charset=utf-8','.css':'text/css','.js':'application/javascript'}[f.suffix])

    def do_POST(self):
        if self.headers.get('Host') != HOST or self.headers.get('Origin') != ORIGIN:
            return self.send_error(403)
        try:
            n = int(self.headers.get('Content-Length', 0))
            if not 0 < n <= 20000000:
                return self.send_error(413)
            data = self.rfile.read(n)
            if self.path in ('/api/audio/transcriptions','/api/chat/completions'):
                req = urllib.request.Request('https://api.mistral.ai/v1/'+self.path[5:], data,
                      {'Content-Type':self.headers['Content-Type'],'Authorization':self.headers.get('Authorization','')})
                with urllib.request.urlopen(req,timeout=240) as r:
                    return self.send(200,r.read())
            if self.path != '/youtube' or self.headers.get('X-Import') != 'video':
                return self.send_error(404)
            url = canonical(data.decode())
            with tempfile.TemporaryDirectory() as folder:
                subprocess.run([sys.executable,'-m','yt_dlp','--ignore-config','--no-playlist',
                    '--max-filesize','1G','--no-cache-dir','-f',
                    'bv[ext=mp4][vcodec^=avc1][height<=1080]+ba[ext=m4a]/b[ext=mp4]',
                    '--merge-output-format','mp4','-o','video.%(ext)s','--',url],
                    cwd=folder,timeout=1200,check=True)
                f = pathlib.Path(folder)/'video.mp4'
                self.send_response(200)
                self.send_header('Content-Type','video/mp4')
                self.send_header('Content-Length',str(f.stat().st_size))
                self.end_headers()
                with f.open('rb') as src:
                    shutil.copyfileobj(src,self.wfile)
        except urllib.error.HTTPError as e:
            self.send(e.code,e.read() or b'{}')
        except ValueError:
            self.send_error(400)
        except (BrokenPipeError,ConnectionResetError):
            pass
        except (OSError,subprocess.SubprocessError):
            self.send_error(502)

if __name__ == '__main__':
    with http.server.ThreadingHTTPServer(('127.0.0.1',8765),Handler) as server:
        print(ORIGIN, flush=True)
        webbrowser.open(ORIGIN+'/')
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
