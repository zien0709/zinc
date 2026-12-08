# For AI agents working on zinc

Read `CONTRIBUTING.md` first. It is the rule book, and this file only lists what is easiest to get wrong. `tests/test_agent_files.py`
checks that everything named here exists and that every settled decision of `CONTRIBUTING.md` is repeated below, so this page cannot
quietly go stale.

## Settled decisions

A change against one of these will be declined. If you think one is wrong, say so in an issue and change nothing.

- **The terminal screen is Traditional Chinese, and stays that way.**
- **A visitor is never forwarded by itself when pre-flight found something about the target, and there is no switch for it.**
- **Every page a visitor sees says that zinc only forwards.**

The reasons, and the files that enforce each one, are under "Decisions that are settled" in `CONTRIBUTING.md`.

## Before you say something works

1. Set up with `pip install -e ".[dev]"`, then run `pytest -q`. Read the failures; do not summarise a run you did not read.
2. A new behaviour has a test that fails without it, and a mutant in `tools/mutate.py`. Run that mutant with `python tools/mutate.py` and its id.
3. Generated files are never edited by hand: the regions between `sync:` comments in the README files, `docs/data/tui.json`, and the numbers on
   the website. Change the source, run `python tools/sync_docs.py`, and commit what it changed. `python tools/sync_docs.py --check` must pass.
4. Support the oldest Python that `pyproject.toml` names, not only the one you are running.
5. Say in the pull request what you did not run: a platform you could not try, a test you reasoned about but did not execute.

## Commits

- The first line is a Conventional Commit: `feat(form): what it does`. The body says why.
- A `feat`, `fix` or `perf` change has a record, `changes/<id>.json`, and its commits end with a `Change: <id>` line. Run
  `python tools/trace.py` to see what is missing. The format is in "Commits and change records" in `CONTRIBUTING.md`; it only reports, it never fails a build.
- Do not change `__version__`, create tags or touch a release. How a release is made is described under "Releases" in `CONTRIBUTING.md`.
- A change under `.github/workflows/` says in the pull request what each changed line does.

## How to write

Write the way `README.md` and `CONTRIBUTING.md` do: plain sentences, concrete numbers, no superlatives, no emoji in headings, and a sentence about
what is not known when something is not known. A claim you did not check is a guess, and a guess says so. Do not describe your own work as
robust, comprehensive or seamless; show the test that makes it so.

## Security

Never put a secret, a real visitor address or a private link in a commit, an issue or a test. A vulnerability goes to a private security advisory on GitHub, not a public issue.
