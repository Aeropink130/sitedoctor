import json
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from resource_probe import Budget, probe
from sitedoctor import origin
from audit import audit_site
from extras import lighthouse
from reporting import render

class AssetHandler(BaseHTTPRequestHandler):
    calls=[]
    def do_HEAD(self):
        self.calls.append(('HEAD',self.path,self.headers.get('Range'),self.headers.get('Accept-Encoding')))
        self.send_response(405 if self.path=='/fallback.css' else 302 if self.path=='/redirect.png' else 200)
        self.send_header('Content-Type','text/css' if self.path.endswith('.css') else 'image/png')
        if self.path=='/redirect.png': self.send_header('Location','/other.png')
        if self.path=='/head.png': self.send_header('Content-Length','12345')
        self.end_headers()
    def do_GET(self):
        self.calls.append(('GET',self.path,self.headers.get('Range'),self.headers.get('Accept-Encoding')))
        if self.path in ('/','/robots.txt','/sitemap.xml'):
            self.send_response(404 if self.path=='/sitemap.xml' else 200)
            self.send_header('Content-Type','text/html' if self.path=='/' else 'text/plain'); self.end_headers()
            self.wfile.write(b'<html lang="es"><title>Fixture</title><h1>Fixture</h1><img src="/range.png" alt=""><img src="/large.png" alt=""><img src="/blocked.png" alt=""><img src="/wrong.png" alt=""><link rel="stylesheet" href="/fallback.css"></html>' if self.path=='/' else b'User-agent: *\nDisallow: /blocked.png\n'); return
        ranged=self.path in ('/range.png','/bad-range.png')
        self.send_response(206 if ranged else 200)
        self.send_header('Content-Type','text/html' if self.path=='/wrong.png' else 'text/css' if self.path.endswith('.css') else 'image/png')
        if ranged: self.send_header('Content-Range','bytes 0-0/700000' if self.path=='/range.png' else 'bytes 1-1/700000'); self.send_header('Content-Length','1')
        if self.path=='/encoded.png': self.send_header('Content-Encoding','gzip'); self.send_header('Content-Length','3')
        if self.path=='/declared.png': self.send_header('Content-Length','3')
        self.end_headers()
        try: self.wfile.write(b'x' if ranged else b'x'*600000 if self.path=='/large.png' else b'abc')
        except (BrokenPipeError,ConnectionResetError): pass
    def log_message(self,*args): pass

class V05Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),AssetHandler); cls.thread=Thread(target=cls.server.serve_forever,daemon=True); cls.thread.start(); cls.url=f'http://127.0.0.1:{cls.server.server_port}/'
    @classmethod
    def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close(); cls.thread.join()
    def setUp(self): AssetHandler.calls.clear()
    def asset(self,path,budget=None,kind='image'): return probe(self.url+path,origin(self.url),2,budget or Budget(),kind)
    def test_head(self):
        d=self.asset('head.png'); self.assertEqual((d['bytes'],d['status'],d['requests'],d['body_bytes_read']),(12345,'pass',1,0))
    def test_range_total(self):
        d=self.asset('range.png'); self.assertEqual((d['bytes'],d['status'],d['requests'],d['body_bytes_read']),(700000,'warn',2,0)); self.assertIn(('GET','/range.png','bytes=0-0','identity'),AssetHandler.calls)
    def test_bad_range(self): self.assertEqual(self.asset('bad-range.png')['status'],'skip')
    def test_range_ignored_complete(self):
        d=self.asset('fallback.css',kind='css'); self.assertEqual((d['status'],d['bytes'],d['exact'],d['body_bytes_read']),('pass',3,True,3))
    def test_get_header(self):
        d=self.asset('declared.png'); self.assertEqual((d['bytes'],d['body_bytes_read'],d['status']),(3,0,'pass'))
    def test_large_lower_bound(self):
        b=Budget(); d=self.asset('large.png',b); self.assertEqual((d['bytes'],d['status'],d['exact'],b.read),(500001,'warn',False,500001))
    def test_shared_budget(self):
        b=Budget(4); a=self.asset('fallback.css',b,kind='css'); d=self.asset('large.png',b); self.assertEqual((a['bytes'],d['bytes'],d['status'],b.remaining,b.read),(3,1,'skip',0,4)); self.assertEqual(self.asset('large.png',b)['status'],'skip')
    def test_mime_encoding_redirect(self):
        for p in ('wrong.png','encoded.png','redirect.png'): self.assertEqual(self.asset(p)['status'],'skip')
        self.assertFalse(any(c[1]=='/other.png' for c in AssetHandler.calls))
    def test_audit_module_states(self):
        d=audit_site(self.url,2,1,0,images=4,resources=2); m=d['modules']; self.assertEqual(m['images']['state'],'partial'); self.assertEqual(m['images']['evaluated'],2); self.assertEqual(m['resources']['state'],'completed'); self.assertFalse(any(c[1]=='/blocked.png' for c in AssetHandler.calls)); self.assertEqual(d['coverage']['image_evaluated'],2); self.assertEqual(d['score_model'],'weighted-rules-v3'); self.assertEqual(audit_site(self.url,2,1,0)['modules']['images']['state'],'not_requested')
    def test_lighthouse_and_safe_render(self):
        report={'finalUrl':self.url,'categories':{'performance':{'score':.99,'auditRefs':[{'id':'legacy'},{'id':'modern'},{'id':'passed'}]}},'audits':{'legacy':{'score':.4,'title':'<script>unsafe</script>','details':{'type':'opportunity','overallSavingsMs':100,'overallSavingsBytes':500}},'modern':{'score':.5,'metricSavings':{'LCP':250,'FCP':-2},'title':'Modern insight'},'passed':{'score':1,'details':{'type':'opportunity'}},'network-requests':{'details':{'items':[{'url':self.url+'main.js','transferSize':100,'resourceSize':250},{'url':'https://other.invalid/third','transferSize':20},{'url':'x','transferSize':-5}]}}}}
        data=audit_site(self.url,2,1,0); data['language']='es'; l=lighthouse(data,report); data['lighthouse']=l; self.assertEqual(l['performance_score'],99); self.assertEqual([x['id'] for x in l['opportunities']],['modern','legacy']); self.assertEqual(l['network']['transfer_bytes_sum'],120); self.assertEqual(l['network']['transfer_sizes_known'],2); self.assertEqual(l['network']['requests'],3); self.assertEqual(l['network']['resource_bytes_sum'],250); h=render(data); self.assertIn('Módulos opcionales',h); self.assertIn('Solicitudes de red del navegador',h); self.assertIn('&lt;script&gt;unsafe',h); self.assertNotIn('<script>',h); self.assertIsNone(data['scores']['Performance']['score'])
    def test_empty_lighthouse(self):
        l=lighthouse({'target':self.url},{'finalUrl':self.url,'categories':{'performance':{'score':.99}},'audits':{}}); self.assertFalse(l['network']['available']); self.assertIsNone(l['network']['transfer_bytes_sum']); self.assertEqual(l['opportunities'],[])

if __name__=='__main__': unittest.main()
