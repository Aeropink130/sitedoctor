"""Run the actual frozen executable on a local fixture and a verified HTTPS URL."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from sitedoctor import VERSION

class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        body=b'<html lang="en"><title>Smoke</title><h1>Smoke</h1><img src="/asset.png" alt=""></html>'
        mime='text/html'; status=200
        if self.path=='/robots.txt': body=b'User-agent: *\nAllow: /'; mime='text/plain'
        elif self.path=='/sitemap.xml': body=b''; status=404
        elif self.path=='/asset.png': body=b'abc'; mime='image/png'
        self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_HEAD(self):
        self.send_response(200); self.send_header('Content-Type','image/png' if self.path=='/asset.png' else 'text/html'); self.send_header('Content-Length','3'); self.end_headers()
    def log_message(self,*args): pass

def main():
    exe=Path(sys.argv[1] if len(sys.argv)==2 else 'dist/sitedoctor/sitedoctor.exe').resolve()
    def run(*args): return subprocess.run([str(exe),*args],check=True,timeout=90,capture_output=True,text=True,encoding='utf-8',errors='replace')
    assert run('--version').stdout.strip()==VERSION
    run('--help')
    server=ThreadingHTTPServer(('127.0.0.1',0),Fixture); thread=Thread(target=server.serve_forever,daemon=True); thread.start()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'smoke.json'; h=Path(tmp)/'smoke.html'
            run(f'http://127.0.0.1:{server.server_port}/','--images','1','--lang','es','--report',str(h),'--json-report',str(p))
            d=json.loads(p.read_text(encoding='utf-8')); assert d['coverage']['html_pages']==1 and d['modules']['images']['evaluated']==1 and 'Resumen ejecutivo' in h.read_text(encoding='utf-8')
            q=Path(tmp)/'https.json'; run('https://example.com/','--timeout','10','--report',str(q)); t=json.loads(q.read_text(encoding='utf-8'))
            assert any(c['name']=='TLS certificate' and c['status']=='pass' for c in t['checks']), 'Verified TLS smoke failed'
            assert any(c['name']=='HTTP response' and c['status']=='pass' for c in t['checks']), 'HTTPS GET smoke failed'
    finally: server.shutdown(); server.server_close(); thread.join()
    print('Frozen executable smoke passed: local HTML, JSON, asset size and verified HTTPS')
if __name__=='__main__': main()
