# Security Policy

## Supported Versions

Security fixes are applied to the latest release line on the default branch.

| Version | Supported |
| ------- | --------- |
| 3.0.x   | Yes       |
| < 3.0   | No        |

## Reporting a Vulnerability

**Please do not open a public GitHub Issue for security vulnerabilities.**

Instead, please report security issues privately using **GitHub Security Advisories**:

1. Navigate to the repository's **Security** tab on GitHub.
2. Click **Report a vulnerability** to open a private draft advisory.
3. Include a clear description, affected platform/version, reproduction steps, and (if applicable) a suggested remediation.

We aim to acknowledge reports within 72 hours and coordinate a fix before public disclosure.

## Security Model & Best Practices

- **Management Password vs. Inference API Key**:
  - When deploying via *Wake & Deploy*, the desktop client generates a dedicated management password for Gradio and ComfyUI (HTTP Basic Auth user: `omnihub`).
  - OpenAI- and Anthropic-compatible endpoints (`/v1/chat/completions`, `/v1/messages`) use a separate inference key configured in the API Gateway panel.
  - Share the management password only with trusted administrators.
- **Local Credential Storage**:
  - On Windows, sensitive settings (`aiStudioApiKey`, `hfToken`, `gmailConfig.app_password`) are encrypted locally via Windows DPAPI (`dpapi:v1:`).
  - Never commit `settings.json`, `token.json`, `*.xcconfig`, `*.jks`, `*.keystore`, `.env`, or API keys to version control.
- **Progressive App Lock & Windows Hello**:
  - You can enable an optional local app lock (password and/or Windows Hello) with idle auto-lock in **Settings**. Locked states enforce HTTP `403` guards on sensitive local API actions while keeping the language switcher accessible.
- **Screen-Sharing & Screenshot Masking**:
  - Always enable the privacy masking toggle before recording demos, streaming, or sharing screenshots. It masks emails, `*.gradio.live` / `*.trycloudflare.com` tunnel URLs, runtime endpoints, and API keys across UI labels and console logs.
- **Headless Google Drive Mounting**:
  - Mounting Drive without a browser copies an OAuth refresh token into the remote Colab VM's `rclone` configuration. Any third-party custom node running under the same user inside the VM could read that token. Install only trusted nodes and consider isolating sensitive data in a separate Google account.
- **OAuth Client in Mobile Apps**:
  - The iOS and Android clients include the public installed-app OAuth client identifier from `google-colab-cli` (no private server secret) to provide zero-config login. Users who prefer full isolation can paste their own Google Cloud Desktop `client_secret.json` directly in the app settings to override it.
- **Running `app.py` Directly**:
  - The cloud runtime wraps Gradio and ComfyUI behind `nginx` and OpenSSL. Ensure both are installed in your Linux environment and provide a strong 24–256 character management password when prompted.
