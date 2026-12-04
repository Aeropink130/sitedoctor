import json
import tempfile
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from audit import audit_site, safe_target
from sitedoctor import origin, fetch
from extras import load_json
from reporting import write_report

class Handler(BaseHTTPRequestHandler):
    seen=[]
    def do_GET(self):
        self.seen.append(self.path)
        if self.path=='/truncated':
            self.send_response(200); self.send_header('Content-Type','text/html'); self.send_header('Content-Length','100'); self.end_headers(); self.wfile.write(b'abc'); return
        if self.path=='/chunked':
            self.send_response(200); self.send_header('Transfer-Encoding','chunked'); self.end_headers(); self.wfile.write(b'10\r\nabc'); return
        status=404 if self.path=='/sitemap.xml' else 200
        self.send_response(status); self.send_header('Content-Type','text/plain' if self.path=='/robots.txt' else 'text/html'); self.end_headers()
        self.wfile.write(b'User-agent: *\nAllow: /\n' if self.path=='/robots.txt' else b'<html lang="en"><title>Test</title><h1>Test</h1><base href="http://[broken"><a href="/other">Other</a></html>')
    def do_HEAD(self):
        self.send_response(200); self.send_header('Content-Length','100'); self.end_headers()
    def log_message(self,*args): pass

class BetaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler); cls.thread=Thread(target=cls.server.serve_forever,daemon=True); cls.thread.start(); cls.url=f'http://127.0.0.1:{cls.server.server_port}/'
    @classmethod
    def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close(); cls.thread.join()
    def test_invalid_base(self):
        Handler.seen.clear(); d=audit_site(self.url,2,3,0)
        self.assertTrue(any(c['name']=='Invalid base URL' for c in d['checks'])); self.assertFalse(d['coverage']['link_graph_complete']); self.assertNotIn('/other',Handler.seen)
    def test_incomplete_length(self):
        with self.assertRaises(OSError): fetch(self.url+'truncated',2)
        d=audit_site(self.url+'truncated',2,1,0); self.assertEqual(d['coverage']['html_pages'],0); self.assertTrue(any(c['status']=='error' for c in d['checks']))
    def test_incomplete_chunked(self):
        with self.assertRaises(OSError): fetch(self.url+'chunked',2)
    def test_head_length_not_body(self): self.assertEqual(fetch(self.url,2,method='HEAD')['status'],200)
    def test_encoded_unsafe_path(self):
        for p in ('%6cogout','%252fdelete','admin%2fsettings','%00foo'):
            self.assertFalse(safe_target(self.url+p,origin(self.url)))
        self.assertTrue(safe_target(self.url+'public',origin(self.url)))
    def test_bad_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'bad.json'
            for content in ('{"x": NaN}', '{"x":'+ '['*2000+'0'+']'*2000+'}'):
                p.write_text(content,encoding='utf-8')
                with self.assertRaises(ValueError): load_json(p)
    def test_preserve_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'report.json'; p.write_text('original',encoding='utf-8')
            with self.assertRaises(FileExistsError): write_report(p,audit_site(self.url,2,1,0))
            self.assertEqual(p.read_text(),'original')
