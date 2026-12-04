"""Bounded identity-representation asset measurements, without executing content."""
from dataclasses import dataclass
import http.client
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener
from sitedoctor import Redirects
from checks_v04 import LIMITS

MAX_READ = 500_001  # one byte beyond the largest warning threshold
TOTAL_READ = 8 * 1024 * 1024

@dataclass
class Budget:
    remaining: int = TOTAL_READ
    read: int = 0


def decimal(value):
    return int(value) if isinstance(value, str) and re.fullmatch(r'[0-9]{1,18}', value) else None


def valid_mime(mime, kind):
    if kind == 'image': return mime.startswith('image/')
    if kind == 'css': return mime == 'text/css'
    if kind in ('js', 'mjs'): return mime in ('text/javascript','application/javascript','application/ecmascript','text/ecmascript')
    return mime.startswith('font/') or mime in ('application/font-woff','application/x-font-ttf','application/octet-stream','application/x-font-opentype')


def probe(url, site, timeout, budget, kind, delay=0):
    """At most HEAD + one GET. A Range-ignored 200 doubles as a bounded GET.

    Count only payload bytes read by the application (not network buffering).
    Do not follow redirects, even within the same origin. No decoded/encoded mixing.
    """
    limit = 500_000 if kind == 'image' else LIMITS[kind]
    attempts=[]
    result={'status':'skip','method':'unknown','bytes':None,'exact':False,'verified_body':False,'threshold':limit,'detail':'','requests':0,'body_bytes_read':0}
    start_read=budget.read
    def finish(status, method, size, exact, detail):
        result.update(status=status,method=method,bytes=size,exact=exact,verified_body=method=='GET complete body',detail=detail+' | '+'; '.join(attempts),body_bytes_read=budget.read-start_read)
        return result
    def measured(method, n, exact):
        return finish('warn' if n>limit else 'pass' if exact else 'skip',method,n,exact,f'{"" if exact else "At least "}{n} bytes; threshold {limit}; {method} (identity representation)')
    for method in ('HEAD','GET'):
        if method=='GET' and delay: time.sleep(delay)
        headers={'User-Agent':'Aeropink-SiteDoctor/0.5 (local diagnostic)','Accept-Encoding':'identity'}
        if method=='GET': headers['Range']='bytes=0-0'
        result['requests']+=1
        try:
            opener=build_opener(Redirects(site,lambda _:False))
            req=Request(url,headers=headers,method=method)
            try: response=opener.open(req,timeout=timeout)
            except HTTPError as exc: response=exc
            with response as r:
                h=r.headers; mime=h.get('Content-Type','').split(';')[0].strip().lower(); encoding=h.get('Content-Encoding','identity').strip().lower()
                length=decimal(h.get('Content-Length','')) if len(h.get_all('Content-Length',[]))==1 and not h.get('Transfer-Encoding') else None
                attempts.append(f'{method} HTTP {r.code}; MIME {mime or "absent"}; encoding {encoding or "identity"}; length {length if length is not None else "unknown"}')
                # HTTP status errors/redirects are not payload sizes.
                if r.code not in (200,206) or not valid_mime(mime,kind) or encoding not in ('','identity'):
                    if method=='HEAD' and (r.code in (200,405,501)): continue
                    break
                if method=='HEAD':
                    if r.code==200 and length is not None: return measured('HEAD declared',length,True)
                    continue
                if r.code==206:
                    match=re.fullmatch(r'bytes 0-0/([0-9]{1,18})',h.get('Content-Range',''),re.I)
                    if match and int(match[1])>=1 and length in (None,1): return measured('Range total declared',int(match[1]),True)
                    break
                if length is not None: return measured('GET declared (Range ignored)',length,True)
                # No valid length: read at most threshold+1, globally shared budget.
                cap=min(limit+1,MAX_READ,budget.remaining); n=0
                while n<cap:
                    amount=min(65536,cap-n)
                    try: chunk=r.read(amount)
                    except http.client.IncompleteRead as exc:
                        partial=len(exc.partial); budget.remaining-=partial; budget.read+=partial; n+=partial
                        return finish('warn' if n>limit else 'skip','GET incomplete',n,False,f'At least {n} bytes; incomplete response; threshold {limit}')
                    budget.remaining-=len(chunk); budget.read+=len(chunk); n+=len(chunk)
                    if not chunk: return measured('GET complete body',n,True)
                return measured('GET bounded lower bound',n,False)
        except (OSError,ValueError,http.client.HTTPException) as exc:
            attempts.append(f'{method}: {str(exc)[:400]}')
            if method=='GET': break
    return finish('skip','unknown',None,False,'No trustworthy identity size')
