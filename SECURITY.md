# Security policy

QuorumAI is a local research tool. Use the latest revision of `main` when reproducing issues.

## Reporting a vulnerability

Use **Security → Report a vulnerability** on the [repository](https://github.com/prameshshinde101-hash/QuorumAI) if private reporting is available. Otherwise, open an issue asking the maintainer for a private contact channel. Leave sensitive details out of public issues and pull requests.

In private, include the affected commit, platform, impact and the smallest synthetic example that demonstrates the problem. Remove API keys, credentials, private model responses and personal data.

## Operating boundaries

- The dashboard binds to the IPv4 loopback interface and has no user accounts. Keep it local. Other processes on the same machine may reach the server.
- Review recorded traces before sharing them. Exported files can include the original observations, tool requests and model responses.
- Use only a trusted local chat server with upstream forwarding disabled. Keep optional runtime files in `.runtime/` and keep private experiments in `runs/`. Both directories are ignored by Git.
- The verifier compares listed files against a separately trusted manifest. It cannot establish whether the checkpoint is safe to load or whether training can resume. The simulator uses an idealized verification step.
- Do not use an approval from this research prototype to authorize a production deployment or model restart.
