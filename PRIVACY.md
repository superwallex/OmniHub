# OmniHub Windows privacy notice

This notice describes the OmniHub Windows portable client and the services it
can connect to. It does not cover the RockyLoom website or other RockyLoom
products. Linked service providers apply their own privacy terms.

## Local storage

OmniHub keeps application settings in an OmniHub folder under Windows
Local AppData (typically `%LOCALAPPDATA%\OmniHub`). Local settings, notebooks,
media, logs and embedded browser sessions can contain data from your work.
Selected sensitive Windows settings, such as configured API keys and the mail
app password, are protected using Windows DPAPI. Do not treat application
folders, exports or logs as safe to share. Media may be stored in your
configured archive or project directories, outside the portable program folder.

## Connected features

| Feature | What may leave the device or be processed by another service | What you can do |
| --- | --- | --- |
| Google OAuth, Colab and Drive | Google handles sign-in and token exchange. Connected runtimes may receive setup requests, job inputs and files, and read or write Drive data as permitted. Headless Drive mounting may place an OAuth refresh token in the remote runtime. | Do not connect the account or mount Drive if you do not want the integration; disconnect and revoke access in the Google account when no longer needed. Only run trusted code and custom nodes in a runtime that can access your files. |
| Google Flow, NotebookLM and AI Studio / Gemini | Embedded pages connect to Google and can use web cookies and sessions. Google processes content supplied to those pages or APIs, such as prompts, files and media. Flow archiving downloads generated content into the chosen local folder. | Do not sign in or use those features if you do not want those transfers. Disable Flow Auto-Download when it is not needed. |
| Model search and downloads, ComfyUI and other user-selected runtimes | Search queries, model names and download requests can reach external providers, including Hugging Face or the configured source or mirror. When a job runs on a remote runtime, its inputs are sent there. Optional tunnels, including Cloudflare or Gradio share endpoints, carry requests to the runtime. | Do not start remote jobs, installs or tunnels you do not need. Disconnect endpoints and shut down active runtimes when finished. Review the provider and custom-node terms before sending sensitive inputs. |
| API gateway and connected clients | Requests sent through the gateway can contain prompts, attachments and keys used for authentication. A remote backend receives requests routed to it. Separate client applications have their own data practices. | Keep the gateway and configured integrations off when not needed, restrict access and do not publish keys or endpoint credentials. |
| Scheduled tasks and email alerts | An enabled schedule can make background status requests. Configured mail alerts send recipients and notification content through the selected SMTP provider, such as Gmail. | Stop active schedules and disable or remove the mail configuration if you do not want background checks or alerts. |

Provider notices: [Google](https://policies.google.com/privacy),
[Hugging Face](https://huggingface.co/privacy),
[Cloudflare](https://www.cloudflare.com/privacypolicy/), and
[Microsoft](https://www.microsoft.com/en-us/privacy/privacystatement).
WebView2 and hosted pages can have their own network activity and settings.
For other configured endpoints or apps, see the notice from their operator.

The application's compute-status views show operational information about a
connected runtime, such as GPU/RAM usage and remaining compute units. This
notice does not claim that third-party services are telemetry-free or that the
application never makes background network requests.

## Removing the Windows portable client and its data

1. Stop active schedules, close the client and stop any remote runtimes you
   no longer need.
2. Back up notebooks and media you want to keep. Delete the extracted program
   directory to remove the portable client. Deleting it is not the same as
   deleting settings or media.
3. To remove local app data as well, review and remove the OmniHub application
   data folder and any selected archive or download folders you no longer
   need. If you used the optional global Claude configuration action, undo it
   with the in-app restore option before removing the client.
4. For data held by third parties, use the provider's deletion and account
   controls. Disconnect or revoke unused access and keys. Removing local
   files does not remove remote copies.

For private security reports, see [SECURITY.md](SECURITY.md). For general
questions, contact the [repository maintainer](https://github.com/superwallex).
