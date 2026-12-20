# Code signing policy

## Scope and current status

This policy covers the Windows x64 portable release of OmniHub from the
[official public repository](https://github.com/superwallex/OmniHub).
The published v3.0.0 Windows ZIP contains an unsigned OmniHub executable.
SignPath Foundation is being evaluated for future releases. OmniHub does not
currently claim that any Windows release is signed by SignPath Foundation.

## Maintainer and release responsibilities

- **Authors and reviewers:** The [repository maintainer](https://github.com/superwallex)
  is the current public maintainer contact. The maintainer reviews contributions
  from people who do not have commit access before merging them.
- **Signing approvers:** No SignPath signing approver has been activated yet.
  Before signing is enabled, this policy will name the approved maintainer
  accounts. Each production signing request will require a trusted maintainer
  to review its source revision, CI results and signing scope and approve it
  manually.
- **Account security:** Anyone responsible for signing must use MFA on GitHub
  and SignPath before receiving signing access.

## What will be signed

The intended initial scope is the project-built `OmniHub.exe`, produced by
the public [Windows GitHub Actions workflow](.github/workflows/build-windows.yml).
Third-party libraries and system components included in the portable package
will not be signed under the OmniHub signing policy. Releases will identify
the build version and provide a SHA-256 checksum of the final release ZIP.
A checksum verifies a download against the published value; it is not a publisher
signature.

See [Windows build and verification](docs/windows-build.md) and
[GitHub Releases](https://github.com/superwallex/OmniHub/releases).

## Privacy and reporting

See the [OmniHub Windows privacy notice](PRIVACY.md) for local storage, networked
features and third-party services. Report security concerns as described in
[SECURITY.md](SECURITY.md).
