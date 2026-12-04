"""Verify the release archive and smoke-test the extracted Windows binary."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
import zipfile
from sitedoctor import VERSION

def main():
    root=Path(__file__).resolve().parent
    out=root/'release-assets'
    name=f'sitedoctor-{VERSION}-windows-x64.zip'
    archive=out/name
    expected=(out/'SHA256SUMS.txt').read_text(encoding='ascii').split()
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    if expected != [digest,name]:
        raise SystemExit('Release SHA256 mismatch')
    required={'sitedoctor.exe','LICENSE','README.md','Start-SiteDoctor.cmd','BUILD-INFO.json',
              'third-party-licenses/OpenSSL-3.5.9-LICENSE.txt',
              'third-party-licenses/OpenSSL-3.5.9-ATTRIBUTION.txt',
              'third-party-licenses/CPython-3.14.10-license.rst',
              'third-party-licenses/CPython-and-bundled-components-LICENSE.txt'}
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(archive) as z:
            names=z.namelist()
            for n in names:
                p=PurePosixPath(n)
                if p.is_absolute() or '..' in p.parts or '\\' in n or ':' in n:
                    raise SystemExit('Unsafe archive path')
            if len(set(n.lower() for n in names)) != len(names) or z.testzip() is not None:
                raise SystemExit('Invalid ZIP')
            if not required.issubset(names):
                raise SystemExit('Missing required package files')
            dlls={PurePosixPath(n).name.lower() for n in names if n.lower().endswith('.dll')}
            if dlls!={'python314.dll','libssl-3.dll','libcrypto-3.dll'}:
                raise SystemExit(f'Unexpected DLL inventory: {sorted(dlls)}')
            if not any(n.startswith('third-party-licenses/pyinstaller/') for n in names):
                raise SystemExit('Missing PyInstaller license')
            info=json.loads(z.read('BUILD-INFO.json'))
            if info['version']!=VERSION or set(n.lower() for n in info['dlls'])!=dlls:
                raise SystemExit('Build metadata mismatch')
            z.extractall(tmp)
        subprocess.run([sys.executable,str(root/'smoke_windows.py'),str(Path(tmp)/'sitedoctor.exe')],check=True,timeout=240)
    print(f'Verified distribution: {name} {digest} ({archive.stat().st_size} bytes)')

if __name__=='__main__': main()
