# Public release notes

This is the public clone of the Fuse Box V3 source. It was sanitized before release:

- All API keys, tokens, passwords, and password hashes were removed and replaced with REPLACE_ME placeholders or file paths to be created on your own box.
- The release-signing public key in the updater was replaced with a placeholder. Generate your own Ed25519 key pair for signing releases.
- All personal names were replaced with role labels (Owner, Partner, Child A, Child B, Child C, Grandparent).
- All email addresses were replaced with user@example.com.
- All real IP addresses were replaced with addresses from the 192.0.2.0/24 documentation range (TEST-NET-1), and all MAC addresses with locally administered placeholders.
- Real domains were replaced with example.com, the GitHub account name with your-username, and the household location (weather coordinates and place name) with generic values.
- Sample board data (names, street addresses, and towns in demo cards) was replaced with sample values.
- Compiled Python cache files and the git history were excluded. This clone starts from a single clean snapshot.

Configuration files keep their structure and key names, so the code runs once the placeholders are replaced with your own values. See .env.example for the one key a self-hosted box can supply directly.
