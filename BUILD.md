# Windows x64 beta build

Run the CI workflow or use a clean Windows x64 Python 3.14.10 environment:

```
python -m unittest discover -v
python -m pip install pyinstaller==6.22.3
python -m PyInstaller --noconfirm --clean --onedir --name sitedoctor sitedoctor.py
python smoke_windows.py
python package_windows.py
```

The onedir bundle retains ssl, _ssl, libssl and libcrypto. Do not exclude them. The smoke test uses a local HTTP fixture and a public HTTPS example.com request with real certificate validation. A failure blocks artifact creation; investigate network failures instead of bypassing TLS.

The build generates a ZIP and SHA256SUMS.txt in release-assets. Extract the entire directory; do not copy only the executable. The binary is unsigned and may trigger Windows reputation warnings. Node/Chrome/Lighthouse are optional external installations, not bundled. Python is not required for the frozen executable.

Publication gate: review the exact CI logs and artifact, validate checksums, inspect BUILD-INFO.json and all included notices against the shipped DLLs (especially OpenSSL and Microsoft runtime notices), scan the archive for unintended files, test the extracted ZIP on Windows without Python, and run optional Lighthouse on a trusted installation. The automatic license check is a preliminary guard, not a legal review; no binary release until notices are verified. No auto-release workflow. PyInstaller and its transitive build dependencies are not fully hash-locked; the build is not asserted reproducible.
