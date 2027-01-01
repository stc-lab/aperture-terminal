# Security

## Reporting

Use the repository's **Security > Report a vulnerability** page. Please do not open a public issue.

## What protects you

- **Local only.** The server listens on 127.0.0.1 and refuses any other address, because it has no login. Requests from other websites are rejected by Host, Origin and fetch-metadata checks, which also stops DNS rebinding.
- **Keys** are optional. They are kept in your data folder with owner-only file permissions (on Windows, your profile's normal protection) or read from `APERTURE_KEY_*`. The API can set a key and never returns one. Logs and errors hide them. They are stored unencrypted, so anyone who can use your account can read them.
- **Outgoing requests** go only to hosts listed by each provider, over HTTPS, including redirects. Nothing about your portfolio, notes or searches is sent, except the search text or symbol a provider needs to answer. No telemetry.
- **Incoming text** is untrusted. XML is parsed without entity expansion, feed links must be http(s), HTML is reduced to text, uploads are capped at 25 MB, and the page has a strict content policy.
- **Python and Node.js**, when missing, are downloaded by the starters into `.tools`. uv and Node.js are checked against fixed SHA-256 fingerprints; uv then fetches Python and checks it against its own list.
- **The embedding model** is downloaded only when you ask and is checked against a fixed SHA-256.
- **CSV exports** neutralise cells that a spreadsheet would run as formulas.

## The browser edition

There is no server to attack. The engine runs in the page, talks directly to the data sources without cookies or referrer, refuses redirects, and loads no third-party script. Its limits:

- Keys, portfolios and notes are unencrypted in the browser's storage. Anyone who can use that browser profile can read them.
- That storage belongs to the web address. All GitHub Pages sites of one account share it, so publish only sites you trust there.
- You trust whoever publishes the page, as they can change it. Use your own copy if in doubt.
- Restoring a backup accepts only the known data files, checks them first, and never loads code.

## What does not

**Extensions are programs with your permissions.** They are not sandboxed. The terminal loads a file only after you approve its exact contents, and asks again if it changes. Read a file before you approve it.

The terminal writes only inside its own folder and its data folder, apart from the usual pip, npm and uv download caches. `backups` in the data folder holds daily copies of your portfolios, notes and settings, without API keys. The data folder is not encrypted. Anyone with access to your computer account can read your portfolios and notes.
