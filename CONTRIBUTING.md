# Contributing to Bilibilive

欢迎参与哔哩哔哩直播控制台的开发。先读 [AGENTS.md](AGENTS.md)，CLI、原生 UI、MCP 与 zuse host 共用 App 和 schema，保持一个操作契约和一条网络实现路径。

## Local verification

Use the Rust toolchain and platform prerequisites in README. Native OBS plugin checks require the documented OBS/Qt6/CMake SDK; they are separate from the ordinary fixtures.

```sh
python scripts/validate.py
python -m unittest discover -s .github/scripts -p test_prepare_cargo_worktrees.py
```

For release-candidate verification only, the documented `python scripts/validate.py --release --obs-plugin` checks native build paths. `bilibilive gui --demo` uses built-in DEMO data and no account service; preview only in an isolated desktop. Preserve Project Z dependency-lock receipts and staged registry manifests as specified by AGENTS.md.

## Review evidence

Record frontend/API surface, affected operation/schema, operating system and actual fixture checks. Use synthetic protocol/RTC/OBS media; do not start a real broadcast, send chat, initiate PK, log into accounts, or access user streams merely to test changes. Do not commit credentials, real capture/playback data, account identifiers or screenshots with private information. Diagnostics stay off MCP stdout. Separate packaging/codec availability, UI visuals and real platform compatibility; note what has not been exercised. Maintainers own the manual/tag-triggered release workflow.


## Contribution workflow

Search existing issues and PRs, then create one focused branch from the default branch. Use the account's shared issue/PR templates or any repository-specific template. Explain the problem, actual tests and remaining limitations; keep unrelated changes out. Sensitive security reports belong in a private vulnerability channel if enabled or a private maintainer contact.

Contributions must be yours to submit and compatible with the existing GPL-3.0 repository license. Preserve applicable notices. Human and AI-assisted contributions use the same evidence and review standard.
