"""Aeropink SiteDoctor: bounded, read-only website diagnostics."""
import argparse
import http.client
from datetime import datetime, timezone
from html.parser import HTMLParser
import re
import socket
import ssl
import sys
import time
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from reporting import add, show, write_report

VERSION = '0.5.0-beta'
MAX_BODY = 512 * 1024


def normalize(value):
    value = value.strip()
    if any(ord(c) < 33 or ord(c) == 127 for c in value):
        raise ValueError('URL cannot contain whitespace/control characters')
    if '://' not in value:
        value = 'https://' + value
    p = urlsplit(value)
    if p.scheme not in ('http', 'https') or not p.hostname or p.username is not None or p.password is not None or '\\' in value:
        raise ValueError('Use an HTTP(S) URL without credentials')
    port = p.port
    if port is not None and not 1 <= port <= 65535:
        raise ValueError('Invalid port')
    return urlunsplit((p.scheme, p.netloc, p.path or '/', p.query, ''))


def origin(url):
    p = urlsplit(url)
    return p.scheme, p.hostname, p.port or (443 if p.scheme == 'https' else 80)


class Redirects(HTTPRedirectHandler):
    def __init__(self, same_origin=None, allowed=None):
        self.chain = []
        self.same_origin = same_origin
        self.allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = normalize(newurl)
        if len(self.chain) >= 5:
            raise HTTPError(req.full_url, code, 'Redirect limit (5)', headers, fp)
        if self.same_origin and origin(newurl) != self.same_origin:
            raise HTTPError(req.full_url, code, 'Cross-origin redirect not followed', headers, fp)
        if self.allowed and not self.allowed(newurl):
            raise HTTPError(req.full_url, code, "Redirect excluded by crawl policy", headers, fp)
        self.chain.append((code, req.full_url, newurl))
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and req.get_method() == "HEAD": redirected.method = "HEAD"
        return redirected


def fetch(url, timeout=5, same_origin=None, allowed=None, method="GET", encoding="identity"):
    handler = Redirects(same_origin, allowed)
    start = time.monotonic()
    opener = build_opener(handler)
    req = Request(url, headers={'User-Agent': 'Aeropink-SiteDoctor/0.5 (local diagnostic)', 'Accept-Encoding': encoding}, method=method)
    try:
        response = opener.open(req, timeout=timeout)
    except HTTPError as e:
        response = e
    except http.client.HTTPException as exc:
        raise OSError(f"Invalid HTTP response: {exc}") from exc
    with response as r:
        try:
            body = r.read(MAX_BODY + 1)
        except http.client.HTTPException as exc:
            raise OSError(f"Incomplete or invalid HTTP body: {exc}") from exc
        if method != "HEAD" and r.code not in (204, 304) and len(body) <= MAX_BODY and r.length not in (None, 0):
            raise OSError("HTTP response ended before declared Content-Length")
        truncated = len(body) > MAX_BODY
        charset = r.headers.get_content_charset() or 'utf-8'
        try:
            decoded = body[:MAX_BODY].decode(charset, errors='replace')
        except (LookupError, UnicodeError):
            decoded = body[:MAX_BODY].decode('utf-8', errors='replace')
        return dict(url=r.geturl(), status=r.code, headers={k.lower(): ', '.join(r.headers.get_all(k)) for k in r.headers.keys()}, body=decoded, sample_bytes=min(len(body),MAX_BODY), truncated=truncated, elapsed_ms=round((time.monotonic()-start)*1000), chain=handler.chain)


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts = []
        self.in_title = False
        self.description = None
        self.canonical = None
        self.robots = []
        self.h1 = 0
        self.lang = None
        self.links = []
        self.base = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'title': self.in_title = True
        elif tag == 'html': self.lang = a.get('lang')
        elif tag == 'h1': self.h1 += 1
        elif tag == 'meta':
            name = (a.get('name') or '').lower()
            if name == 'description': self.description = a.get('content')
            if name in ('robots', 'googlebot'): self.robots.append(a.get('content') or '')
        elif tag == 'link' and 'canonical' in (a.get('rel') or '').lower().split(): self.canonical = a.get('href')
        elif tag == 'base' and self.base is None: self.base = a.get('href')
        elif tag == 'a' and a.get('href'): self.links.append(a['href'])

    def handle_endtag(self, tag):
        if tag == 'title': self.in_title = False

    def handle_data(self, data):
        if self.in_title: self.title_parts.append(data)


def inspect_html(body, headers, checks):
    p = Page(); p.feed(body); p.close()
    title = ' '.join(''.join(p.title_parts).split())
    for name, value in [('Title', title), ('Meta description', p.description), ('Canonical', p.canonical), ('HTML language', p.lang)]:
        add(checks, name, 'pass' if value and value.strip() else 'warn', value or 'Not found in inspected HTML; review if applicable')
    add(checks, 'H1', 'pass' if p.h1 == 1 else 'info', f'{p.h1} in inspected HTML (not a ranking score)')
    robots = ', '.join(p.robots + [headers.get('x-robots-tag', '')]).strip(', ')
    add(checks, 'Indexing directives', 'warn' if re.search(r'\bnoindex\b', robots, re.I) else 'info', robots or 'No explicit directives found; indexing not guaranteed')
    return p


def tls_check(url, timeout, checks):
    p = urlsplit(url)
    if p.scheme != 'https':
        add(checks, 'TLS', 'warn', 'Final URL is not HTTPS'); return
    try:
        with socket.create_connection((p.hostname, p.port or 443), timeout=timeout) as conn:
            with ssl.create_default_context().wrap_socket(conn, server_hostname=p.hostname) as secured:
                cert = secured.getpeercert()
                expiry = datetime.fromtimestamp(ssl.cert_time_to_seconds(cert['notAfter']), timezone.utc)
                days = (expiry - datetime.now(timezone.utc)).days
                add(checks, 'TLS certificate', 'warn' if days < 14 else 'pass', f'{secured.version()} | certificate verified | expires {expiry.isoformat()} ({days} days)')
    except (OSError, ValueError, KeyError) as exc:
        add(checks, 'TLS certificate', 'error', exc)


def link_targets(p, url, limit):
    seen = set()
    try:
        base = normalize(urljoin(url, p.base)) if p.base else url
    except ValueError:
        return
    for href in p.links:
        if href.startswith('#'): continue
        try:
            target = normalize(urljoin(base, href))
            if origin(target) != origin(url) or target == url or target in seen: continue
            # Avoid query strings and typical state-changing links; not a security guarantee.
            if urlsplit(target).query or re.search(r'/(logout|signout|delete|remove|unsubscribe)(/|$)', urlsplit(target).path, re.I): continue
        except ValueError:
            continue
        seen.add(target)
        yield target
        if len(seen) >= limit: return


def diagnose(url, timeout, links):
    checks = []
    p = urlsplit(url)
    try:
        addresses = sorted({r[4][0] for r in socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme=='https' else 80), type=socket.SOCK_STREAM)})
        add(checks, 'System DNS (A/AAAA)', 'pass', ', '.join(addresses))
    except OSError as exc:
        add(checks, 'System DNS', 'error', exc)
    try:
        r = fetch(url, timeout)
    except (OSError, ValueError) as exc:
        add(checks, 'HTTP', 'error', exc)
        tls_check(url, timeout, checks)
        return checks
    final = r['url']; headers = r['headers']
    add(checks, 'HTTP', 'pass' if 200 <= r['status'] < 300 else 'warn', f"{r['status']} | {final} | {r['elapsed_ms']} ms (includes sample transfer)")
    add(checks, 'Redirects', 'info', '\n'.join(f'{code} {src} -> {dest}' for code, src, dest in r['chain']) or 'None')
    tls_check(final, timeout, checks)
    if urlsplit(final).scheme == 'https' and urlsplit(final).port in (None,443):
        try:
            probe = urlunsplit(('http',urlsplit(final).netloc,'/','',''))
            h = fetch(probe,timeout)
            add(checks, 'HTTP to HTTPS', 'pass' if h['url'].startswith('https://') and 200 <= h['status'] < 300 else 'warn', f"{h['status']} {h['url']}")
        except (OSError,ValueError) as exc: add(checks,'HTTP to HTTPS','info',exc)
    for header in ('strict-transport-security','content-security-policy','x-content-type-options','referrer-policy','permissions-policy','x-frame-options'):
        if header == 'strict-transport-security' and not final.startswith('https://'): continue
        add(checks, header, 'info', headers.get(header) or 'Absent; review applicability (presence alone does not establish security)')
    page = None
    if 'html' in headers.get('content-type','').lower() and 200 <= r['status'] < 300:
        if r['truncated']: add(checks,'HTML sample','info','Truncated at 512 KiB; checks may be incomplete')
        page = inspect_html(r['body'],headers,checks)
    else: add(checks,'HTML checks','skip','Response is not successful HTML')
    for path in ('/robots.txt','/sitemap.xml'):
        target = urljoin(final,path)
        try:
            res = fetch(target,timeout,origin(final))
            content_type = res['headers'].get('content-type','')
            expected = ('text/plain' in content_type.lower()) if path.endswith('.txt') else bool(re.search(r'<(?:\w+:)?(?:urlset|sitemapindex)\b',res['body'],re.I))
            add(checks,path,'pass' if 200 <= res['status'] < 300 and expected else 'info',f"HTTP {res['status']} | {content_type} | basic presence/type check only")
        except (OSError,ValueError) as exc: add(checks,path,'info',exc)
    if page and links:
        for target in link_targets(page,final,links):
            try:
                res = fetch(target,timeout,origin(final))
                add(checks,'Link sample','pass' if 200 <= res['status'] < 300 else 'warn',f"HTTP {res['status']} {target}")
            except (OSError,ValueError) as exc: add(checks,'Link sample','warn',f'{target}: {exc}')
    return checks


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('url',nargs='?',help='Website you are authorized to inspect')
    ap.add_argument('--timeout',type=int,default=5,choices=range(1,16),metavar='1-15')
    ap.add_argument('--links',type=int,default=0,choices=range(0,11),metavar='0-10',help='Compatibility option: increases page budget to at least 1 + N; only use on safe authorized pages')
    ap.add_argument('--pages',type=int,default=1,choices=range(1,31),metavar='1-30',help='Maximum page requests in audit; crawl is opt-in with --pages > 1')
    ap.add_argument('--report',help='New .html, .json or .csv file; never overwritten')
    ap.add_argument('--json-report',help='Optional second output: new JSON report from the same audit')
    ap.add_argument('--lang',choices=('en','es'),default='en',help='HTML report language')
    ap.add_argument('--images',type=int,default=0,choices=range(0,31),metavar='0-30',help='Optional same-origin image candidates (HEAD + bounded fallback)')
    ap.add_argument('--compare',help='Previous SiteDoctor JSON report for the same URL')
    ap.add_argument('--resources',type=int,default=0,choices=range(31),metavar='0-30',help='Optional same-origin CSS/JS/font candidates (HEAD + bounded fallback)')
    lab_group=ap.add_mutually_exclusive_group()
    lab_group.add_argument('--lighthouse-json',help='Optional existing Lighthouse JSON lab report for the same URL')
    lab_group.add_argument('--lighthouse',action='store_true',help='Run locally installed Lighthouse (executes site JS and third-party requests)')
    ap.add_argument('--lighthouse-cli',help='Trusted local Lighthouse CLI .js path (optional)')
    ap.add_argument('--device',choices=('mobile','desktop'),default='mobile')
    ap.add_argument('--lighthouse-timeout',type=int,default=120,choices=range(30,301),metavar='30-300')
    ap.add_argument('--version',action='version',version=VERSION)
    args = ap.parse_args()
    try:
        url = normalize(args.url or input('Website URL: '))
        if not args.url:
            if args.pages == 1 and args.links == 0:
                value = input('Page request limit (1-30, Enter for 1): ').strip()
                if value:
                    args.pages = int(value)
                    if not 1 <= args.pages <= 30: raise ValueError('Page limit must be 1-30')
            if not args.report:
                args.report = input('New report filename (.html, .json or .csv, Enter to skip): ').strip() or None
        from pathlib import Path
        outputs=[Path(p).resolve() for p in (args.report,args.json_report) if p]
        if len(set(outputs))!=len(outputs): raise ValueError('Report paths must be distinct')
        if any(p.exists() for p in outputs): raise FileExistsError('Report already exists; choose a new filename')
        if args.json_report and Path(args.json_report).suffix.lower()!='.json': raise ValueError('--json-report requires .json')
        if args.report and Path(args.report).suffix.lower() not in ('.html','.json','.csv'): raise ValueError('Invalid report extension')
        from audit import audit_site
        from extras import load_json,comparison,lighthouse
        data = audit_site(url,args.timeout,max(args.pages, args.links + 1),images=args.images,resources=args.resources)
        data['language']=args.lang
        data['modules']['comparison']={'state':'not_requested'}
        if args.compare:
            try:
                data['comparison']=comparison(data,load_json(args.compare)); data['modules']['comparison']={'state':'completed'}
            except (ValueError,OSError) as exc:
                data['modules']['comparison']={'state':'failed','error':str(exc)}; print('Comparison unavailable:',exc,file=sys.stderr)
        data['modules']['lighthouse']={'state':'not_requested'}
        if args.lighthouse_json:
            try:
                data['lighthouse']=lighthouse(data,load_json(args.lighthouse_json)); data['modules']['lighthouse']={'state':'completed' if data['lighthouse']['performance_score'] is not None else 'partial','mode':'import'}
            except (ValueError,OSError) as exc:
                data['lighthouse_error']=str(exc); data['modules']['lighthouse']={'state':'failed','mode':'import'}
        if args.lighthouse:
            from lighthouse_runner import run_lighthouse
            try:
                data['lighthouse']=run_lighthouse(data,args.device,args.lighthouse_timeout,args.lighthouse_cli)
                data['modules']['lighthouse']={'state':'completed' if data['lighthouse']['performance_score'] is not None else 'partial','mode':'local_cli','device':args.device}
            except (ValueError,OSError) as exc:
                data['lighthouse_error']=str(exc); data['modules']['lighthouse']={'state':'failed','mode':'local_cli','device':args.device}; print('Lighthouse unavailable:',exc,file=sys.stderr)
        show(data)
        if args.report: write_report(args.report,data); print('Report saved:',args.report)
        if args.json_report: write_report(args.json_report,data); print('Report saved:',args.json_report)
        return 0
    except (ValueError,OSError,EOFError) as exc:
        print('Error:',exc,file=sys.stderr); return 2
    except KeyboardInterrupt: return 130


if __name__ == '__main__': raise SystemExit(main())
