# Windows x64 beta build

Run the CI workflow or use a clean Windows x64 Python 3.14.10 environment:

```
python -m unittest discover -v
python -m pip install pyinstaller==6.22.3
python -m PyInstaller --noconfirm --clean --onedir --name sitedoctor sitedoctor.py
python package_windows.py --prepare-runtime
python smoke_windows.py
python package_windows.py
python verify_release.py
```

The onedir bundle retains ssl, _ssl, libssl and libcrypto. Do not exclude them. The smoke test uses a local HTTP fixture and a public HTTPS example.com request with real certificate validation. A failure blocks artifact creation; investigate network failures instead of bypassing TLS.

Windows 10/11 x64 with the current official Microsoft Visual C++ Redistributable x64 installed is required for the frozen executable. Download it from https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist. The preparation step removes the separate Microsoft runtime DLLs from the fresh dist directory, before smoke testing. Packaging rejects any DLL inventory other than CPython and the two verified OpenSSL DLLs. This avoids separately distributing the Microsoft runtime files; it is not a comprehensive legal opinion about all compiled code.

The build generates a ZIP and SHA256SUMS.txt in release-assets. Extract the entire directory; do not copy only the executable. The binary is unsigned and may trigger Windows reputation warnings. Node/Chrome/Lighthouse are optional external installations, not bundled. Python is not required for the frozen executable.

Publication gate for this beta: all six source test jobs, smoke test on the stripped frozen executable, exact allowed DLL inventory, pinned upstream notices and SHA-256/CRC verification of the ZIP, followed by a smoke test from the extracted ZIP on Windows CI. The initial beta was also tested by the owner before removing the separate runtime DLLs. Clean-machine testing and optional Lighthouse with the revised ZIP remain recommended; CI is not a clean end-user machine. The one-time release job is scoped to the explicitly approved main-branch release commit and must not overwrite an existing tag or release. The notices review is preliminary, not a legal audit. PyInstaller and its transitive build dependencies are not fully hash-locked; the build is not asserted reproducible.

The checked-in third-party notices include the upstream OpenSSL 3.5.9 license and attribution and CPython 3.14.10 license documentation. These are pinned to the versions declared by CPython's v3.14.10 PCbuild/python.props. Packaging rejects any different runtime version or bundled OpenSSL DLL that does not match the Python installation. This supplements, rather than replaces, the installed CPython LICENSE.txt. Review the complete shipped dependency inventory before publishing.
