# Windows build and verification

The official Windows x64 portable artifact is built in the public
[Build OmniHub Windows App workflow](../.github/workflows/build-windows.yml)
on a GitHub-hosted Windows runner. The workflow builds with PyInstaller,
smoke-tests the packaged executable, creates the portable ZIP, and generates
its SHA-256 checksum before uploading the release artifacts.

## Trace a download to a build

1. On [GitHub Releases](https://github.com/superwallex/OmniHub/releases),
   record the release tag, commit and ZIP checksum. For v3.0.0, see
   [build #4](https://github.com/superwallex/OmniHub/actions/runs/50596092526).
2. In the [public workflow history](https://github.com/superwallex/OmniHub/actions/workflows/build-windows.yml),
   select the successful run for that tag and revision. Review the workflow
   and the published Windows asset.
3. In PowerShell, run
   `Get-FileHash .\OmniHub-Windows-x64.zip -Algorithm SHA256` and compare it
   with that release's `SHA256SUMS.txt`. Do not run a mismatched download.
   A matching hash does not establish the publisher's identity.
4. For a future signed version, use
   `Get-AuthenticodeSignature .\OmniHub\OmniHub.exe` after extraction.
   Check the signature status and expected publisher against the
   [code signing policy](../CODE_SIGNING_POLICY.md).

## Build from the published source

Use the exact release tag on a clean Windows x64 machine with Python 3.12.
The workflow installs [Windows requirements](../windows_app/requirements-windows.txt),
generates the app icon, and builds
[OmniHub.spec](../windows_app/OmniHub.spec). The equivalent build steps
(from the repository root in PowerShell) are:

```powershell
python -m pip install -r windows_app/requirements-windows.txt
python windows_app/generate_icon.py
pyinstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller windows_app/OmniHub.spec
```

CI currently packages the committed `windows_app/web_dist` files. To rebuild
the front end from source separately, run `npm ci` and `npm run build` in
`windows_app/web_ui` with a compatible Node.js toolchain; the output overwrites
`windows_app/web_dist`. This is not currently a step in the Windows workflow.

This documents verifiable CI provenance, not byte-for-byte reproducibility:
runner images, Python patch versions and minimum-version Python requirements
can resolve differently over time. Rebuilding or signing may yield a different
hash.
