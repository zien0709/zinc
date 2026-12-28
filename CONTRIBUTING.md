# Contributing to zinc

Thanks for looking. zinc is small enough that one person can hold all of it in their head, and the aim is to keep it that way:
every behaviour has a test that fails if the behaviour breaks.

If you are an AI agent, read `AGENTS.md` after this page: it lists what agents get wrong most often.

## Set up

```
git clone https://github.com/zien0709/zinc
cd zinc
pip install -e ".[dev]"
pytest -q                          # everything (a few minutes: it drives a real terminal and browser)
```

Python <!-- sync:python-floor -->3.10<!-- /sync:python-floor --> or newer. You do not need cloudflared to run the tests: they use a fake one (`tests/fake_cloudflared.py`). The `dev` extras also install
`cryptography`: the browser tests make a throw-away certificate with it, so that a target they open is a real `https://` address
(a plain `http://` target now gets the confirmation page, see below). Without it those tests skip.

## What a good change looks like

1. **A test that fails without your change.** For a bug, write the test first and watch it fail.
2. **Mutation check.** `python tools/mutate.py` breaks the code on purpose, one small change at a time, and every one of those
   bugs must be caught by a test. If you add behaviour, add a mutant for it in `tools/mutate.py` (a one-line entry: file, the text
   to replace, what to replace it with, what bug that represents, which tests should catch it). A mutant that survives means a
   behaviour nobody is checking. `python tools/mutate.py S4 K1` runs only those; `MUTATE_JOBS=4` runs four at once.
3. **Plain words in the UI.** Every setting has a one-line explanation a non-programmer can follow. If you add a setting, add the
   line (see `zinc/options.py`) and it appears in the settings screen automatically.
4. **Say what you did not verify.** Be honest in the pull request about what was only reasoned about, not run.

Pull requests: one change each, a short description of the problem, and the test output. Bug reports: what you ran, what you
expected, what happened, and your OS and Python version.

## Decisions that are settled

These were chosen on purpose. A pull request against one will most likely be declined, so please open an issue first.

- **The terminal screen is Traditional Chinese, and stays that way.** One language keeps every screen, every help text, every test, and
  the copy of the screen on the website (`docs/data/tui.json` is generated from the code by `tools/sync_docs.py`, and the "Try it" screen
  is checked against the real rules by `tests/test_sim_parity.py`) in step; a second language would
  double all of that and invite forks that drift. The website and the pages visitors see are bilingual, and the website's "Every key"
  table explains each key in English. A change that makes a confusing screen clearer is welcome. On the Linux kernel console, which
  cannot draw Chinese, zinc says so in ASCII and the README shows how to get a console that can.
- **A visitor is never forwarded by itself when pre-flight found something about the target, and there is no switch for it.** Every
  mode ends in one function, `_pass_through` in `zinc/server.py`; it asks `review_reasons` (`zinc/reputation.py`) and, if there is a
  reason, shows the confirmation page instead of redirecting. The host's own settings that quieten a check on their screen (`l0_off`,
  `l0_levels`) are deliberately not an input to it. Do not add a second place that sends a visitor to a target, an argument that skips the
  page, or a setting that turns it off. `tests/test_review_reasons.py` and `tests/test_review_page.py` are written to fail if you do.
- **Every page a visitor sees says that zinc only forwards.** The sentence is the `disclaimer` string and cannot be removed with `brand`
  or any other setting.

## Adding a feature, step by step

Every step ends with a command that tells you it is done. `tests/test_contributing.py` checks that every file, command, flag and
mutant id named in this section exists, so the list cannot quietly go out of date.

### 1. Write the test first, and watch it fail

Put it next to the tests for the same area:

| What you are changing | Where its test goes |
|---|---|
| a setting (`zinc/options.py`) | `tests/test_options.py`; a setting that changes behaviour also gets a case in `tests/test_settings_wiring.py` |
| what the terminal screen does (`zinc/tui.py`) | `tests/test_tui.py` or `tests/test_tui_settings.py`; they press real keys in a fake terminal |
| what a visitor sees, who gets in (`zinc/server.py`, `zinc/pages.py`) | `tests/test_server.py` |
| how the new-link form reads what you typed (`zinc/view.py`) | `tests/test_admin_features.py` |
| link checking and scanning | `tests/test_scan_locale.py`, `tests/test_reputation.py` |
| the website (`docs/`) | `tests/test_site.py`; anything a person clicks goes in `tests/test_site_browser.py`; another language, `tests/test_i18n.py` and `tests/test_i18n_browser.py` |
| the numbers and sentences that appear in several places | `tests/test_sync_docs.py` |
| the workflows (`.github/workflows/`) | `tests/test_workflows.py`, `tests/test_pages_workflow.py` |
| any line that reads or writes text (`open`, `read_text`, `write_text`, a subprocess with `text=True`) | say `encoding="utf-8"`. On a Windows PC set up for Chinese the default is cp950, not UTF-8, and `tests/test_encoding.py` fails the build for any call that leaves it out |

Run just that file until it fails for the right reason: `pytest tests/test_options.py -q`.

### 2. Change the code

Keep the change small enough that you can say in one sentence what it does. If you add a setting, write its label and one-line
help in `zinc/options.py` (a setting without help fails `tests/test_options.py`).

### 3. Update the single source of truth

Numbers and sentences that appear in the README, the website and the CI are written once and copied by `tools/sync_docs.py`.
Edit the source, never a copy:

| You changed | Edit | If you forget |
|---|---|---|
| a setting | nothing: the count and the list come from `zinc/options.py` | the next step rewrites them |
| a key of the terminal screen | add or change its entry under `tui_help` in `docs/data/project.json` | the sync fails: "zinc/tui.py has the key for ... but tui_help ... does not explain it" |
| a dependency in `pyproject.toml` | add it under `stack` in `docs/data/project.json` | the sync fails: "pyproject.toml needs ... but project.json does not list it" |
| what zinc can do, the highlights | `docs/data/project.json` | README and site disagree; `--check` fails |
| a game mode, or a key, a form field or a preset of the terminal screen | `TEACHING.md` is generated from the same data, but its hand-written part explains each game mode by name | `tests/test_teaching.py` fails until the mode is explained there |
| an answer in the FAQ or the "Frequently Questioned Answers" | `docs/data/faq.json` | headings and quotes are checked against the real README text |
| something zinc cannot do, inherits from Cloudflare, or has not verified | `docs/data/limits.json`; a "cannot" also needs `test_proof_<id>` in `tests/test_limits.py` | the sync fails and names the claim whose proof is missing; an `UNVERIFIED` in `zinc/` that no entry names is refused too |
| the number of tests, mutants, hashing rounds, or the oldest Python | nothing by hand | run the sync below: they are counted from the code |
| an install channel (apt, winget, Homebrew, ...) | `docs/data/channels.json`, then `python tools/site_data.py --check` | the site shows the wrong steps |
| how the terminal looks | `python tools/make_screens.py`, commit the new SVGs | the screenshots show an old screen |
| the version, tag or file names of the release a person is to try on a real server | `VERSION`, `TAG` and the file names at the top of `field-test/ft`, and the steps in `field-test/PLAYBOOK.md` | `tests/test_field_test.py` fails: the kit is pinned to the version it is for |
| a rule that the "Try it" screen copies (`zinc/options.py`, `zinc/models.py`, `zinc/view.py`) | the same rule in `docs/sim.js` | `tests/test_sim_parity.py` fails and prints the input that came out differently |

Then rewrite the copies and prove nothing is stale:

```
python tools/sync_docs.py            # rewrites the README, docs/index.html and docs/data/tui.json
python tools/sync_docs.py --check    # exits 1 and names the file if anything is still out of date
```

Adding a test or a mutant changes a counted number, so run the first command again after step 5 as well. The Pages workflow runs
`--check`, so a forgotten sync fails the build instead of reaching visitors.

### 4. Run the tests, from small to large

```
pytest tests/test_options.py -q      # your own file first
pytest -q                            # everything; real terminal and browser sessions run here, so allow a few minutes
pytest -q -n 2 --dist loadscope      # the same on two workers (pytest-xdist is in the dev extra)
python tools/site_data.py --check    # only if you touched docs/data/channels.json
```

On two cores the second line is about twice as fast: the whole suite took 237 s instead of 457 s on a two-core Linux machine, and
270 s instead of 485 s on the author's Windows PC (December 2026, both measured). Write `-n 2`, not `-n auto`: four workers ran that
Windows PC out of network buffers (`WinError 10055`). `loadscope` keeps all the tests of one file on one worker, so the browser a file
starts is started once per file and not once per worker. For this to stay true a test must not assume it is alone: start servers on
port 0 and ask for `tmp_path`, never a port or a path written down. `tests/test_parallel.py` reads every test for both habits and runs
the files that use sockets and tunnels on two workers.

Browser tests need `pip install playwright` and `playwright install chromium`, and the parity tests need `node`; without them
those tests are skipped, not failed. Say in the pull request if you could not run them.

### 5. Does it need a new mutant?

`tools/mutate.py` plants one bug at a time and every planted bug must make a test fail. Add a mutant when your change adds
something a wrong-but-plausible edit could break while all the tests still pass:

| Your change adds | Plant this |
|---|---|
| a check or limit (a guard, a permission, a validation) | replace the condition with `False`, or delete the guard |
| a number (a default, a boundary) | move it by one: `>=` to `>`, `12` to `13` |
| a sentence the user reads | change one word; if nothing fails, the sentence is not pinned by any test |
| a branch only some inputs reach | swap the two bodies |
| a rule copied into `docs/sim.js` | break the copy; the parity test must fail |

An entry is one line: an id, the file, the exact text to replace, the replacement, the bug it stands for, and the test files that
should catch it. Copy a neighbour in `tools/mutate.py`. Then:

```
python tools/mutate.py --list        # every id; pick a free one with the same letter as the area
python tools/mutate.py S4 K1         # run only these (put your own id here)
```

Set `MUTATE_JOBS=4` to run four at a time.

`killed` means a test noticed. `SURVIVED` means a behaviour nobody checks: strengthen the test, not the mutant. `BROKEN` means the
text to replace no longer matches the code. `SKIPPED` means nothing was checked here: its tests need a browser or node and there is
none (also when only some of them do, and the rest passed), or (on Windows) only a test that Windows skips could catch it, such as one
that needs a pseudo-terminal. Install them (below) and run it again, or run it on Linux. The runner starts every mutant's tests with
your environment as it is, so a test of a line that sets a variable has to remove that variable for its child itself (CI sets
`PYTHONIOENCODING` and `PYTHONUTF8` for every job).
Run `python tools/sync_docs.py` afterwards: the mutant count on the site is counted from this file.

### 6. Commit

* Commit the generated files together with the change that caused them: `docs/data/tui.json`, the regions between
  `<!-- sync:... -->` markers in the README files and `docs/index.html`. A reviewer then sees the source and its copies move together.
* One change per commit, a first line that says what the change does ("Let Enter submit the new-link form"), and a body that
  says why, and what you did not verify.
* A `feat`, `fix` or `perf` commit also belongs to a change record, and says so with a `Change: <id>` line at the end of its message: see
  "Commits and change records" below. `python tools/trace.py` shows what is missing; today it only reports (see "Commits and change records" for when that changes).
* Before pushing: `python tools/sync_docs.py --check` and `pytest -q` both succeed.

## Commits and change records

zinc keeps, for every change a user can notice, a short record written by a person: what changed, why, and what would notice if it
stopped being true. A tool reads the record and the git history side by side and says where they disagree. Today this is **shadow
mode**: `python tools/trace.py` prints a report and never fails a build, so there is nothing to be afraid of. It counts from the day
named in `changes/_config.json`; older commits are not judged, and no hash is ever stored in a record, so history can still be tidied.

The same file holds the switch: with `"mode": "enforce"` a finding makes the command exit 1, and a pull request check built on it
fails. `python tools/trace.py --strict` does that for one run, so you can see what enforcing would say before anyone turns it on.
The project turns it on by changing that one word, on purpose, in a commit of its own.

### The commit

The first line is a Conventional Commit: `type(scope): what it does`. The type is one of `feat`, `fix`, `perf` (what a user can notice),
`refactor`, `docs`, `test`, `ci`, `build`, `chore`, `style`, `revert`. A `!` after the type or scope (`feat(form)!: ...`) marks a change
that breaks something. The body says why, and what you did not verify.

A `feat`, `fix` or `perf` commit, and any commit with a `!`, must belong to a change record. The exception is a commit whose scope says it
touches no user: `tests`, `ci`, `tools`, `docs`, `repo`, `build` or `deps`. A `fix(tests): ...` is not something anyone can notice.

A commit belongs to a record in one of two ways. Either its last paragraph carries the trailer (the same kind of line as
`Co-Authored-By`, and a commit may carry several):

```
fix(form): refuse a lifetime that is infinite

An infinite lifetime made the list crash. Not tried on Windows.

Change: no-infinite-lifetime
Co-Authored-By: Name <name@example.com>
```

or it adds or edits `changes/<id>.json` itself. A `Change:` line anywhere but the last paragraph is not a trailer and does not count.

### The record

`changes/<id>.json`, where the id is lower-case letters, digits and hyphens (2 to 64) and is also the file name. A person writes it
and the tool never does. The first real one is `changes/trace-p1.json`; `changes/_config.json` is the settings and not a record.

```json
{
  "id": "no-infinite-lifetime",
  "title": "A link's lifetime can no longer be infinite",
  "kind": "fix",
  "why": "inf was accepted, saved, and crashed the list screen on the next start.",
  "claims": [
    {
      "id": "c1",
      "text": "The form refuses inf, nan and anything over ten years.",
      "tests": ["tests/test_infinite_lifetime.py"],
      "mutants": ["IF1", "IF2", "IF3"]
    }
  ],
  "limits": ["Not tried on macOS."]
}
```

* `"kind"` is one of the commit types above. A `feat`, `fix` or `perf` record needs at least one claim, and at least one commit of that
  type must belong to it (a `fix` that repairs a feature's own mistake may belong to the feature's record).
* A claim says one thing that is true after the change. `"tests"` names tests the way pytest does (`tests/test_trace.py`,
  `tests/test_trace.py::test_name`, `tests/test_trace.py::TestClass::test_name`) and `"mutants"` names ids from `tools/mutate.py`. A `feat`,
  `fix` or `perf` claim names at least one of the two: something that would notice.
* `"limits"` is what you did not verify. Saying so is how a record earns trust.
* `"impact"` is optional and is one of `security` or `breaking`. It moves the change to the top of the release notes. Leave it out otherwise.
* There is no `"evidence"` key. That one is reserved for the machine, and a record that has it is refused.

### Release notes

`python tools/release_notes.py` drafts them from the records, the commits since the last release, the default settings and, in CI, the
results of the run. It needs the whole history and the tags. The release run and a manual rehearsal both put the draft in the job summary
and keep it as the `release-notes` artifact; it creates no release and publishes nothing.

The order is fixed. Security fixes come first; then what behaves differently even if you change nothing (breaking changes, changed or new
default settings); then features, fixes and speed, and inside each the change with more claims first. What was not checked always has a
section of its own. Each change says, folded, why it is where it is.

### The report

```
python tools/trace.py
python tools/trace.py --range v0.2.0..HEAD
python tools/trace.py --markdown
python tools/trace.py --json
```

It prints how many commits it judged, each record with the commits that belong to it, and the findings. A finding is a sentence, never a
failure:

| finding | meaning |
|---|---|
| `bad-config` | `changes/_config.json` is missing or wrong, so nothing is judged |
| `bad-record` | a record is not written the way this page asks |
| `unknown-change` | a commit names a record that does not exist |
| `not-conventional` | a first line is not a Conventional Commit |
| `unbound-change` | a `feat`, `fix` or `perf` commit that no record claims |
| `kind-mismatch` | the commit and its record disagree on what kind of change this is |
| `claim-without-check` | a claim of a `feat`, `fix` or `perf` record names no test and no mutant |
| `test-missing` | a claim names a test that does not exist |
| `mutant-missing` | a claim names a mutant that does not exist |

What a clean report does **not** mean: that the tests a claim names really check it, that the claim is true, or that the commits before
adoption were good. It means the records and the history agree with each other and that what they name exists. Proving the claim, with
evidence the machine writes itself, comes later and will be announced here before it can fail anything.

Whoever sends a change, a person or an AI agent, writes the record the same way: the claims are the sentences you would want a reviewer
to be able to check, and `"limits"` is where you say what you did not try.

## Security

zinc scans where links point and refuses flagged targets, never stores visitor IPs, and sends the visitor page with a strict
Content-Security-Policy. Changes near that (the server, the scanner, the webhook payloads) get extra scrutiny. If you find a
vulnerability, please do not open a public issue: [SECURITY.md](SECURITY.md) says how to report it privately, what counts and what to expect.

## The website (`docs/`)

The site is plain HTML, CSS and JavaScript with no build step and nothing loaded from other servers. Open `docs/index.html` in a
browser, or serve it: `python -m http.server -d docs`.

* **Both languages live in the same page.** Every English element is followed by its Traditional Chinese twin
  (`<span lang="en">` then `<span lang="zh-Hant">`). `tests/test_site.py` fails if one is missing.
* **Install channels** (apt, winget, .deb, Homebrew, ...) are not in the HTML. They come from `docs/data/channels.json`:

  ```json
  {"id": "winget", "status": "available", "os": ["windows"],
   "title": {"en": "winget", "zh": "winget"},
   "steps": [{"cmd": "winget install Zien.zinc"}],
   "note": {"en": "...", "zh": "..."}}
  ```

  `status` is `available` (shows the steps) or `soon` (shows `soon_note` only). Add a `probe` and a `soon` channel switches to
  `available` by itself once the thing exists: `{"type": "winget", "id": "Zien.zinc"}` looks in microsoft/winget-pkgs,
  `{"type": "url", "url": "https://.../Release"}` waits for an apt repository to answer, and
  `{"type": "release-asset", "pattern": "*.deb"}` waits for a release to carry a `.deb` (use `{file}` in a command to insert its
  name). Check an edit with `python tools/site_data.py --check`; it lists every problem in plain words.
* **Numbers and sentences that appear in more than one place** (what zinc can do, the tech stack, how many settings, tests and
  mutants there are, the FAQ) live in `docs/data/project.json` and `docs/data/faq.json`. `python tools/sync_docs.py` copies them
  into the README files and the page, and `--check` fails if a copy is stale. Do not edit between `<!-- sync:... -->` markers by
  hand. The steps are in "Adding a feature" above.
* **The "Try it" screen** is a working copy of the terminal screen written in `docs/sim.js`, fed by the generated
  `docs/data/tui.json` (the real keys, settings and limits). It repeats the real program's rules, so
  `tests/test_sim_parity.py` sends the same inputs through `zinc/options.py`, `zinc/models.py` and `zinc/view.py` and through
  `docs/sim.js` and fails if a single answer or error message differs. It needs `node`.
* **Release data** (version, files, SHA-256, PyPI version, star count) is fetched when the site is deployed by
  `tools/site_data.py`. Do not edit `docs/data/site.json` by hand: the committed copy is the "no release yet" placeholder
  (`python tools/site_data.py --offline`, then set `generated` to `null`).
* **Terminal screenshots** are rendered from the real program with demo data: `python tools/make_screens.py`. Run it again
  when the interface changes and commit the new SVGs.
* **Deployment** is `.github/workflows/pages.yml`. In the repository settings, set Pages to *Build and deployment, Source:
  GitHub Actions*. It rebuilds on changes to `docs/`, when a release is published, weekly, and on demand.
* **Chinese text and the handwriting font.** The font holds only the characters the page uses. When you write a Chinese character that is not in it,
  `tests/test_site.py` fails and names the missing ones; `python tools/subset_font.py --from <folder>` rebuilds the font (the tool's
  docstring says where to get the slices).
* **Weight.** `python tools/weight.py` prints what a visitor downloads to open the page, in English and in Chinese (the handwriting font is only
  fetched for Chinese), and `--check` fails if either is over its budget: 250 KB and 550 KB, set in the tool and quoted in the FAQ answer `light`,
  which `tests/test_weight.py` keeps in step. It finds the files by reading the page and its scripts, so a new font or script is counted by itself.
* Tests: `pytest tests/test_site.py tests/test_site_data.py tests/test_i18n.py`. With Playwright installed (`pip install playwright`,
  `playwright install chromium`) `tests/test_site_browser.py` and `tests/test_i18n_browser.py` also drive a real browser, and so does the Pages
  workflow before anything is published.

## Adding a language to the website

The page has English and Traditional Chinese built in. Any other language is one JSON file in `docs/i18n/`; no HTML is edited and no
code changes. Visitors pick it from the language menu, which appears as soon as `docs/i18n/index.json` lists a language.

1. **Start the file:** `python tools/i18n.py new ja "日本語"`. The tag is a language tag such as `ja`, `ko` or `pt-BR` (`en` and `zh-Hant`
   are built in); the name is what the language is called in itself. It writes `docs/i18n/<tag>.json`, with every English text of the page and
   an empty `"text"` to fill in, and lists the language in `docs/i18n/index.json`.
2. **Translate.** An entry looks like `"1a2b3c4d": {"en": "...", "text": ""}`. Write the translation in `"text"` and leave `"en"` alone: it is how the
   page knows the English has not changed since you translated it. Translate as much as you like. Whatever is left empty stays English.
3. **Follow three rules** (`python tools/i18n.py check` enforces them, and the page ignores any entry that breaks them):
   * Keep the same tags in the same order as the English (`<code>`, `<b>`, `<a>`, `<br>`), written **without attributes**: no `href`, no `class`, no
     `onclick`. Links and everything else come from the English page, so a translation cannot change where a link goes.
   * A number the build works out is written `{tests}`, `{mutants}`, `{settings}` and so on, exactly as in the English: keep it and the page puts
     the current number there, so the translation does not go out of date when a count changes. A tag the script fills in (a version, a star
     count) is written empty: `<b></b>`.
   * Text is text. No comments, no scripts; `&lt;` shows a `<`.
4. **See where things land:** `python tools/i18n.py pseudo --out docs/i18n/qps-ploc.json` writes a made-up language that wraps every
   translatable piece in `⟦ ⟧`. List it in `index.json` to look at the page with it, then take both out again before you commit.
5. **Check:** `python tools/i18n.py check` says what is wrong and how much is translated. After the English changes,
   `python tools/i18n.py update ja` adds the new texts and drops the ones that are gone. A text whose English changed falls back to English until
   you translate it again.
6. **Open a pull request** with `docs/i18n/<tag>.json` and `docs/i18n/index.json`. The Pages workflow runs the check and the tests before anything is
   published: `pytest tests/test_i18n.py tests/test_i18n_browser.py`.

Not translated yet: the page title, image descriptions, the "Try it" screen and the typed demo. Right-to-left languages are not supported. A
language other than Traditional Chinese is shown in the visitor's own system fonts.

## Releases

Pushing a tag `vX.Y.Z` runs the release workflow: tests on every Python and system, security scans, wheels, single-file programs,
and a report. Everything is attached to a **draft** release; publishing it by hand is what makes it public and refreshes the
website.

The tag must name the version the package says it is. Change `__version__` in `zinc/__init__.py` first, then check the tag you
are about to push:

    python tools/ci_plan.py --check-tag v0.2.0

The release workflow runs the same check before it builds anything and stops with a message when they disagree, because the
wheel and the PyPI upload take their version from `__version__`, not from the tag. A pre-release is tagged `v0.2.0-rc.1` (also
`-beta.1`, `-alpha.1`; Python writes that version `0.2.0rc1`). Keep the dash: it is what makes the GitHub release a pre-release.
The `.deb` inside it is named after the tag (`zinc_0.2.0-rc.1_amd64.deb`) but its own version is `0.2.0~rc.1`, made by
`python tools/ci_plan.py --deb-version v0.2.0-rc.1`: in Debian's ordering a hyphen would make the pre-release sort *after* `0.2.0`, and apt would
never upgrade anyone from it; a tilde sorts before it.

### Version numbers

- `0.1.x`: fixes, and changes that add nothing a user would notice. Nothing about what a link does or what a settings file means changes.
- `0.2.0`, `0.3.0`, ...: new features (a gate, a check, a setting, a screen). While the first number is 0 anything may still change, and a
  change that makes an old settings file or saved data stop working is named at the top of the release notes.
- `1.0.0`: only when the settings file and the stored data (links, visit counts) are stable enough that an upgrade is expected to
  never break them, and a tagged release has been run end to end (executables, report, PyPI upload, draft release) at least once.

### Hand testers a beta

A beta gives people the newest features without building from source. It is the same run as a release, with three differences: the tag
carries a pre-release word, nothing goes to PyPI, and the release stays a pre-release after you publish it.

1. Set `__version__` to `0.2.0b1`, commit it, then check the tag: `python tools/ci_plan.py --check-tag v0.2.0-beta.1`.
2. Leave the repository variable `PUBLISH_PYPI` unset. Testers do not need PyPI, because the wheel is on the release page.
3. **Rehearse the whole run by hand before the tag exists.** In the *Actions* tab press *Run workflow* on `main` with `platforms` = `all`,
   `tests` = `full` and *mutation* ticked. That runs what a tag run can fail on (the tests on Linux, Windows and macOS, mutation, the real
   cloudflared check, security, packaging and the PyInstaller programs) without a tag and without a release. Only the experimental Nuitka
   builds are left out: they may fail without failing a run. Only a green rehearsal gets a tag. The tests on macOS only ever run there and on a tag, so a test that cannot work on a Mac
   (beta 2's did: a fixture asked a tmux that the runner does not have to stop a server) shows up in the rehearsal, where fixing it is
   free, and not on the tag, where it cannot be undone.
4. Push the tag `v0.2.0-beta.1`. The run writes a **draft** pre-release. Read `REPORT.md`. After re-running the same tag, check that there is
   still one draft and not two: that `gh release view` finds a draft by its tag is **UNVERIFIED**.
5. Press *Publish* on the draft. A pre-release is never marked "Latest", so `/releases/latest`, and the website that reads it, keep showing
   the last full release.
6. Tell testers: `pipx install https://github.com/zien0709/zinc/releases/download/v0.2.0-beta.1/zinc_link-0.2.0b1-py3-none-any.whl`, or
   download the program from the release page, and report what `zinc --version` prints (`zinc 0.2.0b1`).
7. The next beta is `0.2.0b2` and `v0.2.0-beta.2`. Never move or reuse a tag: it names what was built. If a tagged run fails, fix `main` and
   use the next number: beta 2's run failed on that macOS fixture, was never published, and beta 3 is the first build with the fix. The
   failed run and its tag stay as the record. The real release is `0.2.0`.
8. The README (both languages) and the FAQ item `beta` already tell testers how to get the beta. They name the files from `__version__`, so for the next beta change the address in `README.md`, `README.zh-Hant.md` and `docs/data/faq.json`; `tests/test_beta.py` says what each must contain. For the real release, remove all three: the same test fails until they are gone.

### Rehearse with a release candidate

Nothing after `pytest` has run on a real tag yet: the executable builds, the report, the PyPI upload and the draft release are written
and linted, but **UNVERIFIED** by an actual run, and the first run is expected to need fixes. Rehearse before the first real one:

1. Set `__version__` to `0.2.0rc1` and commit it, then check the tag: `python tools/ci_plan.py --check-tag v0.2.0-rc.1`.
2. Leave the repository variable `PUBLISH_PYPI` unset (or anything but `true`), so nothing can be uploaded. A version on PyPI can never be
   used again, even if you delete it, so a release candidate must never go there by accident.
3. If you are counting minutes, set `ZINC_RELEASE_SKIP` (for example `mutation,macos`), or run the workflow by hand from the *Actions* tab and
   tick only what you want.
4. Push the tag `v0.2.0-rc.1`. The dash makes the draft release a pre-release. Read `REPORT.md`; fix what the run found.
5. Delete the draft release and the tag when you are done (`git push --delete origin v0.2.0-rc.1`), set `__version__` to the real version,
   and tag that.

## Licence

By contributing you agree your work is released under the MIT licence (see `LICENSE`).
