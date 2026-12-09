<!-- One change per pull request. Delete what does not apply. -->

## The problem

What was wrong or missing, in a sentence or two. Link the issue if there is one.

## The change

What you changed, and why this way and not another.

## How I know it works

- [ ] A test that fails without this change (name it)
- [ ] `pytest -q`: the last lines of the output are pasted below, failures included
- [ ] Mutants: I ran `python tools/mutate.py` with the ids I added, or I say here why none applies
- [ ] `python tools/sync_docs.py --check` passes, and the files it generates are committed with the change

## Voice and limits

- [ ] Before I changed anything I wrote three sentences, below, about how the project sounds
- [ ] If this adds or lifts something zinc cannot do, I changed `docs/data/limits.json` and its proof test in `tests/test_limits.py`

## Commits

- [ ] First lines are Conventional Commits
- [ ] A `feat`, `fix` or `perf` change has a `changes/<id>.json` record and a `Change: <id>` line; `python tools/trace.py` shows nothing new it did not show before

## What I did not verify

Be specific: what was only reasoned about, which platforms were not tried. "Nothing" is rarely true.

## Who wrote it

If an AI agent wrote any of this, say which one. It is welcome here; it is just better to know.
