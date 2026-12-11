# Notes for AI coding assistants

- Write everything that goes into git in English: code, comments, docs, commit messages, pull
  request titles and descriptions, and issue text. Chat with the maintainer can be in any language.
- Follow CONTRIBUTING.md. Run `python3 -m pytest` before pushing.
- This repository uses SHA-256 commit ids. `actions/checkout` can't fetch them, so the workflows in
  `.github/workflows/` check out with plain git. Keep it that way.
- BurPi switches mains-powered heating elements. Never weaken a safety check, and keep the API
  restricted to the local network (see `burpi/access.py`).
- New features and larger changes ship as a beta first: in the same pull request, raise
  `__version__` in `burpi/__init__.py` to the next beta (`0.3.0-beta.1`, then `-beta.2`, …; start a
  new minor version after a stable release). Merging to `main` publishes the pre-release
  automatically. Small fixes and docs-only changes don't need a version bump. Stable releases are
  made by the maintainer (docs/install.md, "Making a release").
