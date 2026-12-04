import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from sitedoctor import normalize, origin, inspect_html, link_targets, fetch, diagnose
from reporting import write_report


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/redirect':
            self.send_response(302); self.send_header('Location','/'); self.end_headers(); return
        if self.path == '/external':
            self.send_response(302); self.send_header('Location','https://example.com/'); self.end_headers(); return
        if self.path == '/loop':
            self.send_response(302); self.send_header('Location','/loop'); self.end_headers(); return
        code, typ, body = {
            '/': (200,'text/html','<html lang="en"><title>Site &amp; test</title><meta name="description" content="Test"><h1>Hi</h1><a href="/missing">Broken</a></html>'),
            '/robots.txt': (200,'text/plain','User-agent: *\nAllow: /'),
            '/sitemap.xml': (200,'application/xml','<urlset></urlset>'),
            '/large': (200,'text/html','a'*600000),
        }.get(self.path,(404,'text/plain','not found'))
        self.send_response(code); self.send_header('Content-Type',typ); self.end_headers(); self.wfile.write(body.encode())
    def log_message(self,*args): pass


class SiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        cls.thread=Thread(target=cls.server.serve_forever,daemon=True); cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}/'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()
    def test_normalize(self): self.assertEqual(normalize('example.com#abc'),'https://example.com/')
    def test_reject_credentials(self):
        for s in ['https://user:pass@example.com','ftp://example.com','https://example.com:99999','https://exa mple.com']:
            with self.subTest(s=s), self.assertRaises(ValueError): normalize(s)
    def test_redirect(self):
        r=fetch(self.url+'redirect'); self.assertEqual(r['status'],200); self.assertEqual(len(r['chain']),1)
    def test_same_origin_redirect(self):
        self.assertEqual(fetch(self.url+'external',same_origin=origin(self.url))['status'],302)
    def test_loop(self): self.assertLessEqual(len(fetch(self.url+'loop')['chain']),5)
    def test_truncation(self): self.assertTrue(fetch(self.url+'large')['truncated'])
    def test_parse_html(self):
        checks=[]; inspect_html('<title>A &amp; B</title><meta name="robots" content="NOINDEX">',{},checks)
        self.assertIn(dict(name='Title',status='pass',detail='A & B'),checks)
        self.assertEqual(next(c['status'] for c in checks if c['name']=='Indexing directives'),'warn')
    def test_link_scope(self):
        p=inspect_html('<a href="/a">a</a><a href="/a">a</a><a href="/logout">no</a><a href="/a?q=b">no</a><a href="https://other.com">no</a>',{},[])
        self.assertEqual(list(link_targets(p,self.url,10)),[self.url+'a'])
    def test_diagnose(self):
        checks=diagnose(self.url,2,1)
        self.assertTrue(any(c['name']=='HTTP' and c['status']=='pass' for c in checks))
        self.assertTrue(any(c['name']=='Link sample' and c['status']=='warn' for c in checks))
        self.assertTrue(any(c['name']=='/sitemap.xml' and c['status']=='pass' for c in checks))
    def test_report(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'r.html'; data=dict(tool='Site',target='<script>',timestamp='now',checks=[dict(name='X',status='info',detail='<script>')]); write_report(p,data)
            self.assertNotIn('<script>',p.read_text()); self.assertIn('&lt;script&gt;',p.read_text())
            with self.assertRaises(FileExistsError): write_report(p,data)

if __name__=='__main__': unittest.main()
