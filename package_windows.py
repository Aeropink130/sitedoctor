"""Package Windows x64 onedir artifact after successful smoke tests."""
import hashlib
import importlib.metadata as md
import json
from pathlib import Path
import platform
import shutil
import ssl
import sys
import zipfile
from sitedoctor import VERSION

ROOT=Path(__file__).resolve().parent

def package():
    if sys.platform!='win32' or platform.machine().lower() not in ('amd64','x86_64') or sys.maxsize<=2**32:
        raise SystemExit('Run on Windows x64 only')
    base=ROOT/'dist/sitedoctor'
    if not (base/'sitedoctor.exe').is_file(): raise SystemExit('Missing executable')
    dlls=[p.name for p in base.rglob('*.dll')]
    if not all(any(n.lower().startswith(prefix) for n in dlls) for prefix in ('libssl','libcrypto')) or not list(base.rglob('_ssl.pyd')):
        raise SystemExit('TLS runtime missing; do not distribute')
    notices=base/'third-party-licenses'; notices.mkdir(exist_ok=True)
    license_file=Path(sys.base_prefix)/'LICENSE.txt'
    if not license_file.is_file(): raise SystemExit('CPython distribution license missing')
    license_text=license_file.read_text(encoding='utf-8',errors='replace').lower()
    if not all(x in license_text for x in ('openssl','apache license')):
        raise SystemExit('OpenSSL license not found in CPython notices; manual review required')
    shutil.copy2(license_file,notices/'CPython-and-bundled-components-LICENSE.txt')
    package_notices={}
    for dist in md.distributions():
        name=dist.metadata['Name']; count=0
        for f in dist.files or []:
            if any(x in f.name.lower() for x in ('license','copying','notice')):
                src=Path(dist.locate_file(f))
                if src.is_file():
                    dst=notices/name/str(f).replace('..','_').replace(':','_')
                    dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dst); count+=1
        package_notices[name]=count
    if not any(k.lower()=='pyinstaller' and v for k,v in package_notices.items()): raise SystemExit('PyInstaller license missing')
    for filename in ('LICENSE','README.md','CHANGELOG.md','SECURITY.md','BUILD.md','Start-SiteDoctor.cmd'):
        shutil.copy2(ROOT/filename,base/filename)
    (base/'BUILD-INFO.json').write_text(json.dumps({'version':VERSION,'python':sys.version,'openssl':ssl.OPENSSL_VERSION,'pyinstaller':md.version('pyinstaller'),'platform':platform.platform(),'dlls':sorted(dlls),'package_notice_counts':package_notices},indent=2),encoding='utf-8')
    out=ROOT/'release-assets'; out.mkdir(exist_ok=True)
    archive=out/f'sitedoctor-{VERSION}-windows-x64.zip'
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(base.rglob('*')):
            if p.is_file(): z.write(p,p.relative_to(base))
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    (out/'SHA256SUMS.txt').write_text(f'{digest}  {archive.name}\n',encoding='ascii')
    print(archive)
if __name__=='__main__': package()
