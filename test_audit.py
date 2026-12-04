import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from audit import audit_site, AuditPage, target_links, finish, page_checks
from reporting import write_report

class Handler(BaseHTTPRequestHandler):
    calls=[]
    def do_HEAD(self):
        self.send_response(200); self.send_header('Content-Encoding','gzip'); self.send_header('Content-Length','123'); self.end_headers()
    def do_GET(self):
        Handler.calls.append(self.path)
        if self.path=='/redirect':
            self.send_response(302); self.send_header('Location','/private'); self.end_headers(); return
        body='<html lang="en"><title>Same title</title><meta name="description" content="Same description"><h1>Hi</h1><h3>Skipped</h3><img src="a.png"><input id="x"><a href="/second">second</a><a href="/missing">missing</a><a href="/private">private</a><a href="/redirect">redirect</a><a href="/logout">logout</a><a href="/foo?q=1">query</a></html>'
        status,typ,text={ '/':(200,'text/html',body), '/second':(200,'text/html',body), '/robots.txt':(200,'text/plain','User-agent: *\nDisallow: /private\n'), '/sitemap.xml':(200,'application/xml','<urlset><url><loc>https://example.com/</loc></url></urlset>')}.get(self.path,(404,'text/plain','missing'))
        self.send_response(status); self.send_header('Content-Type',typ); self.end_headers(); self.wfile.write(text.encode())
    def log_message(self,*args): pass

class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler); cls.thread=Thread(target=cls.server.serve_forever,daemon=True); cls.thread.start(); cls.url=f'http://127.0.0.1:{cls.server.server_port}/'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()
    def setUp(self): Handler.calls.clear()
    def test_default_single(self):
        d=audit_site(self.url,2,1,0); self.assertEqual(d['coverage']['html_pages'],1); self.assertNotIn('/second',Handler.calls)
    def test_budget(self):
        d=audit_site(self.url,2,2,0); self.assertEqual(d['coverage']['requests_attempted'],2); self.assertNotIn('/missing',Handler.calls)
    def test_duplicates(self):
        d=audit_site(self.url,2,6,0); self.assertTrue(any(c['name']=='Duplicate titles' and c['status']=='warn' for c in d['checks']))
    def test_broken(self):
        d=audit_site(self.url,2,6,0); self.assertTrue(any(c['name']=='Internal link' and c['status']=='error' and '/missing' in c['detail'] for c in d['checks']))
    def test_robots_redirect_and_scope(self):
        audit_site(self.url,2,10,0); self.assertNotIn('/private',Handler.calls); self.assertNotIn('/logout',Handler.calls); self.assertNotIn('/foo?q=1',Handler.calls)
    def test_accessibility(self):
        d=audit_site(self.url,2,1,0); self.assertTrue(any(c['name']=='Image alt attributes' and c['status']=='warn' for c in d['checks'])); self.assertTrue(any(c['name']=='Form label hints' and c['status']=='warn' for c in d['checks']))
    def test_compression(self):
        d=audit_site(self.url,2,1,0); self.assertTrue(any(c['name']=='Compression and declared size' and 'gzip' in c['detail'] for c in d['checks']))
    def test_score_exclusions(self):
        d=finish({'checks':[{'category':'SEO','status':'pass'},{'category':'SEO','status':'warn'},{'category':'SEO','status':'skip'},{'category':'SEO','status':'info'}]}); self.assertEqual(d['overall_score'],75); self.assertIsNone(d['scores']['Social']['score'])
    def test_incomplete_html(self):
        rows=[]; p=page_checks(dict(url=self.url,status=200,headers={'content-type':'text/html'},elapsed_ms=5,sample_bytes=10,chain=[],truncated=True,body='<html>'),rows); self.assertIsNone(p); self.assertTrue(any(c['status']=='skip' for c in rows))
    def test_report(self):
        d=audit_site(self.url,2,2,0); d['checks'][0]['detail']='<script>alert(1)</script>'
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'audit.html'; write_report(p,d); html=p.read_text(encoding='utf-8'); self.assertIn('Prioritized findings',html); self.assertNotIn('<script>',html); self.assertIn('&lt;script&gt;',html)
            with self.assertRaises(FileExistsError): write_report(p,d)
    def test_link_filter(self):
        p=AuditPage('<a href="https://other.example/">ext</a><a href="/x?q=1">q</a><a href="/download.zip">zip</a><a href="/good">good</a>'); self.assertEqual(list(target_links(p,self.url)),[self.url+'good'])

if __name__=='__main__': unittest.main()
