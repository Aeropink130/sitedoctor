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


def prepare_system_runtime():
    """Remove separately distributed Microsoft runtime DLLs from this build only."""
    if sys.platform != 'win32':
        raise SystemExit('Windows build required')
    base=ROOT/'dist/sitedoctor'
    if not (base/'sitedoctor.exe').is_file():
        raise SystemExit('Missing executable')
    removed=[]
    for p in base.rglob('*.dll'):
        name=p.name.lower()
        if name.startswith(('api-ms-win-', 'vcruntime', 'msvcp', 'concrt')) or name=='ucrtbase.dll':
            p.unlink()
            removed.append(p.name)
    if not removed:
        print('No separately bundled Microsoft runtime DLLs found')
    print('Excluded Microsoft runtime DLLs:', ', '.join(sorted(removed)))
    validate_dll_inventory(base)

def validate_dll_inventory(base):
    allowed={'python314.dll','libssl-3.dll','libcrypto-3.dll'}
    actual={p.name.lower() for p in base.rglob('*.dll')}
    if actual != allowed:
        raise SystemExit(f'Unexpected DLL inventory: {sorted(actual)}; expected {sorted(allowed)}')

def package():
    if sys.platform!='win32' or platform.machine().lower() not in ('amd64','x86_64') or sys.maxsize<=2**32:
        raise SystemExit('Run on Windows x64 only')
    base=ROOT/'dist/sitedoctor'
    if not (base/'sitedoctor.exe').is_file(): raise SystemExit('Missing executable')
    validate_dll_inventory(base)
    dlls=[p.name for p in base.rglob('*.dll')]
    if not all(any(n.lower().startswith(prefix) for n in dlls) for prefix in ('libssl','libcrypto')) or not list(base.rglob('_ssl.pyd')):
        raise SystemExit('TLS runtime missing; do not distribute')
    notices=base/'third-party-licenses'; notices.mkdir(exist_ok=True)
    license_file=Path(sys.base_prefix)/'LICENSE.txt'
    if not license_file.is_file(): raise SystemExit('CPython distribution license missing')
    # Pin reviewed notices to the exact build/runtime versions. Never bypass TLS.
    python_version = platform.python_version()
    openssl_version = ssl.OPENSSL_VERSION.split()[:2]
    print(f'Runtime: Python {python_version}; {ssl.OPENSSL_VERSION}; OpenSSL numeric info={ssl.OPENSSL_VERSION_INFO!r}')
    if python_version != '3.14.10' or openssl_version != ['OpenSSL', '3.5.9']:
        raise SystemExit(f'Unreviewed runtime: {sys.version}; {ssl.OPENSSL_VERSION}')
    for shipped in base.rglob('*.dll'):
        if shipped.name.lower().startswith(('libssl','libcrypto')):
            installed=Path(sys.base_prefix)/'DLLs'/shipped.name
            if not installed.is_file() or hashlib.sha256(installed.read_bytes()).digest()!=hashlib.sha256(shipped.read_bytes()).digest():
                raise SystemExit(f'OpenSSL DLL provenance mismatch: {shipped.name}')
    shutil.copy2(license_file,notices/'CPython-and-bundled-components-LICENSE.txt')
    pinned=ROOT/'third-party-notices'
    for name in ('OpenSSL-3.5.9-LICENSE.txt','OpenSSL-3.5.9-ATTRIBUTION.txt','CPython-3.14.10-license.rst'):
        source=pinned/name
        if not source.is_file() or not source.stat().st_size:
            raise SystemExit(f'Missing reviewed upstream notice: {name}')
        shutil.copy2(source,notices/name)
    print(f'Runtime notices staged: {ssl.OPENSSL_VERSION}')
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
if __name__=='__main__':
    if sys.argv[1:]==['--prepare-runtime']:
        prepare_system_runtime()
    elif not sys.argv[1:]:
        package()
    else:
        raise SystemExit('Usage: package_windows.py [--prepare-runtime]')
