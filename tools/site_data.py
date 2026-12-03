"""Build docs/data/site.json: everything the website knows that changes over time, fetched when the site is deployed.

    python tools/site_data.py                 # fetch from GitHub / PyPI and write docs/data/site.json
    python tools/site_data.py --check         # only check docs/data/channels.json (no network). Run this after editing it.
    python tools/site_data.py --offline       # no network at all: a "no release yet" file, for previewing locally

What it fetches (the browser could not: GitHub's download links do not allow cross-site reads):
  * the latest published GitHub release: tag, date, every file with size, link, SHA-256 (from the release's SHA256SUMS.txt),
    and what kind of file it is (a single-file program, a .deb, a folder zip ...) and for which system
  * the star count and the latest version on PyPI
  * the install channels in docs/data/channels.json, with their probes run: a channel marked "soon" whose winget package /
    apt repository / .deb now really exists is published as "available" without anyone touching the file

A failed GitHub request stops the build (the site that is already live stays as it is). PyPI being unreachable only
leaves its version out. Standard library only, so the deploy job needs no `pip install`.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

ROOT = Path(__file__).resolve().parent.parent
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/(?!\.{1,2}$)[A-Za-z0-9_.-]{1,100}$")      # GitHub owner/name; never "." or ".."
ID_RE = re.compile(r"^[a-z0-9-]{2,20}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
SAFE_FILE_RE = re.compile(r"^[A-Za-z0-9._+~-]{1,120}$")          # the only file names that may go into a copy-paste command
WINGET_ID_RE = re.compile(r"^[A-Za-z0-9]+(\.[A-Za-z0-9-]+){1,3}$")
OSES = ("macos", "windows", "linux")
STATUSES = ("available", "soon")
CHANNEL_KEYS = {"id", "status", "os", "title", "steps", "note", "soon_note", "link", "probe"}
PYPI_NAME = "zinc-link"
ARCHES = {"linux-x64": ("linux", "x64"), "linux-arm64": ("linux", "arm64"), "windows-x64": ("windows", "x64"),
          "macos-arm64": ("macos", "arm64")}
KIND_RANK = {"binary": 0, "deb": 1, "rpm": 2, "msi": 3, "installer": 4, "folder": 5, "checksums": 6, "report": 7}
SUMMARY_NAME = "ci-summary.json"                       # written by tools/report.py in the release run
CI_VERDICTS = ("ok", "warn", "bad", "skip")
CI_OVERALL = ("ready", "warnings", "blocked", "unchecked")


class SiteDataError(Exception):
    """Something that should stop the deploy."""


# ------------------------------------------------------------------------------------------ assets
def classify_asset(name: str) -> dict[str, Any]:
    """What a release file is, from its name alone. Names come from tools/ci_plan.py (zinc-linux-x64, zinc-windows-x64.exe,
    zinc-macos-arm64, ...-folder.zip, zinc-nuitka-...) plus whatever installers the release adds (.deb .rpm .msi ...)."""
    out: dict[str, Any] = {"os": "", "arch": "", "kind": "other", "tool": "", "experimental": False}
    low = name.lower()
    if name == "SHA256SUMS.txt":
        out["kind"] = "checksums"
        return out
    if name == "REPORT.md":
        out["kind"] = "report"
        return out
    if name == SUMMARY_NAME:
        out["kind"] = "ci-summary"
        return out
    if low.endswith(".cdx.json"):
        out["kind"] = "sbom"
        return out
    if low.endswith((".whl", ".tar.gz")):
        out["kind"] = "package"
        return out
    m = re.fullmatch(r"zinc-(nuitka-)?(linux-x64|linux-arm64|windows-x64|macos-arm64)(-folder\.zip|\.exe)?", low)
    if m:
        out["os"], out["arch"] = ARCHES[m.group(2)]
        out["tool"] = "nuitka" if m.group(1) else "pyinstaller"
        out["experimental"] = bool(m.group(1)) or m.group(2) == "linux-arm64"
        out["kind"] = "folder" if m.group(3) == "-folder.zip" else "binary"
        return out
    arch = "arm64" if re.search(r"arm64|aarch64", low) else ("x64" if re.search(r"amd64|x86_64|x64", low) else "")
    for ext, kind, os_name in ((".deb", "deb", "linux"), (".rpm", "rpm", "linux"), (".msi", "msi", "windows"),
                               (".msix", "installer", "windows"), (".dmg", "installer", "macos"), (".pkg", "installer", "macos")):
        if low.endswith(ext):
            out.update(os=os_name, kind=kind, arch=arch)
            return out
    if low.endswith(".exe"):
        out.update(os="windows", kind="installer", arch=arch)
    return out


def parse_sums(text: str) -> dict[str, str]:
    """`<64 hex>  name` or `<64 hex> *name` lines (what sha256sum writes) -> {name: hex}."""
    sums: dict[str, str] = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(.+?)\s*", line)
        if m:
            sums[m.group(2)] = m.group(1).lower()
    return sums


DOT_SEGMENT = re.compile(r"(^|/)(\.|%2e){1,2}(?=/|$|\?|#)", re.IGNORECASE)


def inside_repo(url: Any, repo: str) -> bool:
    """True only for a plain https link below github.com/<repo>/. A bare prefix test is not enough: a browser resolves
    github.com/<repo>/../../other/x to a different repository, and %2e%2e means the same as '..'."""
    if not isinstance(url, str) or not url.startswith(f"https://github.com/{repo}/"):
        return False
    rest = url[len("https://github.com/"):]
    return not (DOT_SEGMENT.search(rest) or re.search(r"[\s\\<>\"'@\x00-\x1f]", url))


def build_release(rel: dict[str, Any], sums: dict[str, str], repo: str) -> dict[str, Any]:
    assets = []
    for a in rel.get("assets") or []:
        name, url = a.get("name"), a.get("browser_download_url")
        if not isinstance(name, str) or not inside_repo(url, repo):
            continue
        item = {"name": name, "size": int(a["size"]) if isinstance(a.get("size"), int) else None, "url": url,
                "sha256": sums.get(name), **classify_asset(name)}
        assets.append(item)
    assets.sort(key=lambda x: (x["experimental"], KIND_RANK.get(x["kind"], 9), x["os"], x["name"]))
    return {"tag": str(rel.get("tag_name") or ""), "name": str(rel.get("name") or ""), "url": str(rel.get("html_url") or ""),
            "published": str(rel.get("published_at") or ""), "prerelease": bool(rel.get("prerelease")), "assets": assets}


# ------------------------------------------------------------------------------------------ what the release run measured
def _count(v: Any, top: int = 10_000_000) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= top


# per area: the facts the page knows how to say, and how each is checked. Anything else in the file is dropped, not shown.
CI_FACTS: dict[str, dict[str, Callable[[Any], bool]]] = {
    "tests": {"runs": _count, "failed": _count, "jobs": _count, "missing_jobs": _count,
              "coverage": lambda v: v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100)},
    "package": {"wheel": lambda v: isinstance(v, bool), "sdist": lambda v: isinstance(v, bool), "smoke_ok": lambda v: isinstance(v, bool)},
    "executables": {"ok": _count, "expected": _count, "failed": _count, "warnings": _count},
    "mutation": {"caught": _count, "total": _count, "survivors": _count},
    "live": {"passed": _count, "failed": _count, "skipped": _count},
}
CI_SECURITY_COUNTS = {"bandit": ("high", "medium", "low"), "pip_audit": ("vulnerable", "packages"),
                      "pip_audit_floor": ("vulnerable", "packages")}


def _clean_facts(area: str, facts: Any) -> dict[str, Any]:
    """Copy only the facts the page can say, each of the right kind. A malformed fact is left out (the page then says less)."""
    if not isinstance(facts, dict):
        return {}
    out: dict[str, Any] = {}
    if area == "security":
        for key, fields in CI_SECURITY_COUNTS.items():
            sub = facts.get(key)
            if isinstance(sub, dict) and all(_count(sub.get(f)) for f in fields):
                out[key] = {f: sub[f] for f in fields}
        if isinstance(facts.get("python_floor"), str) and re.fullmatch(r"\d{1,2}\.\d{1,2}", facts["python_floor"]):
            out["python_floor"] = facts["python_floor"]
        if facts.get("sbom") is True:
            out["sbom"] = True
        return out
    for key, ok in CI_FACTS.get(area, {}).items():
        if key in facts and ok(facts[key]):
            out[key] = facts[key]
    return out


def clean_ci_summary(data: Any, tag: str, repo: str) -> tuple[Optional[dict[str, Any]], str]:
    """(the summary as the page may use it, "") or (None, why not). Built field by field from what is allowed, never copied
    whole, so an odd file cannot smuggle a sentence or a link onto the page. It must belong to this very release: the summary
    of an older tag is not what the visitor is about to download."""
    if not isinstance(data, dict) or data.get("schema") != 1:
        return None, "not a schema 1 object"
    if not tag or data.get("tag") != tag:
        return None, f"it describes {str(data.get('tag'))[:40]!r}, not {tag!r}"
    if data.get("overall") not in CI_OVERALL:
        return None, "unknown overall verdict"
    if not isinstance(data.get("areas"), list):
        return None, "no list of areas"
    areas, seen = [], set()
    for a in data["areas"]:
        if not isinstance(a, dict) or a.get("id") not in CI_FACTS and a.get("id") != "security" or a.get("id") in seen:
            continue
        if a.get("verdict") not in CI_VERDICTS:
            continue
        seen.add(a["id"])
        areas.append({"id": a["id"], "verdict": a["verdict"], "facts": _clean_facts(a["id"], a.get("facts"))})
    if not areas:
        return None, "no usable area"
    commit, generated, run = data.get("commit"), data.get("generated"), data.get("run_url")
    return {"schema": 1, "tag": tag, "overall": data["overall"], "areas": areas,
            "commit": commit if isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{7,40}", commit) else "",
            "generated": generated if isinstance(generated, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", generated) else "",
            "run_url": run if isinstance(run, str) and re.fullmatch(rf"https://github\.com/{re.escape(repo)}/actions/runs/\d{{1,20}}", run) else ""}, ""


# ------------------------------------------------------------------------------------------ channels
def _text_ok(t: Any, limit: int) -> bool:
    return (isinstance(t, dict) and set(t) == {"en", "zh"}
            and all(isinstance(v, str) and 0 < len(v.strip()) <= limit for v in t.values()))


def _clean_cmd(cmd: Any) -> bool:
    return isinstance(cmd, str) and 0 < len(cmd) <= 500 and not re.search(r"[\x00-\x09\x0b-\x1f\x7f]", cmd)


def validate_channels(data: Any) -> list[str]:
    """Every problem with channels.json, in words an agent (or a person) can act on. Empty list = fine."""
    if not isinstance(data, dict):
        return ["the file must hold one JSON object"]
    problems: list[str] = []
    if data.get("schema") != 1:
        problems.append('"schema" must be 1')
    chans = data.get("channels")
    if not isinstance(chans, list):
        return problems + ['"channels" must be a list']
    if len(chans) > 12:
        problems.append("more than 12 channels")
    seen: set[str] = set()
    for i, c in enumerate(chans):
        where = f"channels[{i}]" + (f" ({c.get('id')})" if isinstance(c, dict) and isinstance(c.get("id"), str) else "")
        if not isinstance(c, dict):
            problems.append(f"{where}: must be an object")
            continue
        for k in sorted(set(c) - CHANNEL_KEYS):
            problems.append(f"{where}: unknown key {k!r} (allowed: {', '.join(sorted(CHANNEL_KEYS))})")
        cid = c.get("id")
        if not isinstance(cid, str) or not ID_RE.match(cid):
            problems.append(f'{where}: "id" must be 2-20 characters of a-z 0-9 and -')
        elif cid in seen:
            problems.append(f"{where}: duplicate id")
        else:
            seen.add(cid)
        if c.get("status") not in STATUSES:
            problems.append(f'{where}: "status" must be "available" or "soon"')
        oses = c.get("os")
        if not (isinstance(oses, list) and oses and all(o in OSES for o in oses) and len(set(oses)) == len(oses)):
            problems.append(f'{where}: "os" must be a non-empty list of {", ".join(OSES)}')
        if not _text_ok(c.get("title"), 24):
            problems.append(f'{where}: "title" must be {{"en": ..., "zh": ...}}, each 1-24 characters')
        steps = c.get("steps", [])
        if not isinstance(steps, list) or len(steps) > 8:
            problems.append(f'{where}: "steps" must be a list of at most 8')
            steps = []
        uses_file = False
        for j, s in enumerate(steps):
            if not isinstance(s, dict) or set(s) - {"cmd", "note"} or not _clean_cmd(s.get("cmd")):
                problems.append(f'{where}: steps[{j}] must be {{"cmd": "<one command, up to 500 characters>"}} (optional "note")')
                continue
            uses_file = uses_file or "{file}" in s["cmd"]
            if "note" in s and not _text_ok(s["note"], 300):
                problems.append(f'{where}: steps[{j}].note must be {{"en": ..., "zh": ...}}')
        for key in ("note", "soon_note"):
            if key in c and not _text_ok(c[key], 400):
                problems.append(f'{where}: "{key}" must be {{"en": ..., "zh": ...}}, each up to 400 characters')
        if c.get("status") == "soon" and "soon_note" not in c:
            problems.append(f'{where}: a "soon" channel needs a "soon_note" (what visitors should do meanwhile)')
        link = c.get("link")
        if link is not None and not (isinstance(link, dict) and _https_ok(link.get("url")) and _text_ok(link.get("label"), 60)):
            problems.append(f'{where}: "link" must be {{"url": "https://...", "label": {{"en": ..., "zh": ...}}}}')
        if c.get("status") == "available" and not steps and not link:
            problems.append(f'{where}: an "available" channel needs "steps" or a "link"')
        probe = c.get("probe")
        if probe is not None:
            problems += [f"{where}: {p}" for p in _probe_problems(probe)]
        if uses_file and not (isinstance(probe, dict) and probe.get("type") == "release-asset"):
            problems.append(f'{where}: "{{file}}" in a step needs a probe of type "release-asset"')
    return problems


def _https_ok(u: Any) -> bool:
    if not isinstance(u, str) or not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?(/[^\s<>\"'\\]*)?", u) or "@" in u:
        return False
    host = urllib.parse.urlsplit(u).hostname or ""
    return "." in host and host != "localhost" and not re.fullmatch(r"[0-9.]+", host)


def _probe_problems(probe: Any) -> list[str]:
    if not isinstance(probe, dict):
        return ['"probe" must be an object']
    kind = probe.get("type")
    if kind == "winget":
        ok = set(probe) == {"type", "id"} and isinstance(probe.get("id"), str) and WINGET_ID_RE.match(probe["id"])
        return [] if ok else ['winget probe must be {"type": "winget", "id": "Publisher.Package"}']
    if kind == "url":
        ok = set(probe) == {"type", "url"} and _https_ok(probe.get("url"))
        return [] if ok else ['url probe must be {"type": "url", "url": "https://host/path"} (a public https address)']
    if kind == "release-asset":
        pat = probe.get("pattern")
        ok = set(probe) == {"type", "pattern"} and isinstance(pat, str) and re.fullmatch(r"[A-Za-z0-9._*?+~-]{2,80}", pat)
        return [] if ok else ['release-asset probe must be {"type": "release-asset", "pattern": "*.deb"}']
    return ['probe "type" must be winget, url or release-asset']


def run_probe(probe: dict[str, Any], release: Optional[dict[str, Any]], http: "Http") -> tuple[Optional[bool], str]:
    """(True | False | None for "could not tell", matched file name or "")."""
    kind = probe["type"]
    if kind == "release-asset":
        names = sorted(a["name"] for a in (release or {}).get("assets", []) if fnmatch.fnmatchcase(a["name"], probe["pattern"]))
        return (bool(names), names[0] if names else "")
    if kind == "winget":
        parts = probe["id"].split(".")
        path = "/".join(["manifests", parts[0][0].lower(), *parts])
        status = http.status(f"https://api.github.com/repos/microsoft/winget-pkgs/contents/{path}")
    else:
        status = http.status(probe["url"], token=False)
    if status is None or status >= 500:
        return None, ""
    return status == 200, ""


def resolve_channels(data: dict[str, Any], release: Optional[dict[str, Any]], http: "Http",
                     warn: Callable[[str], None]) -> list[dict[str, Any]]:
    """The channels as the site should show them: probes run, `{file}` filled in, only what the browser needs."""
    out = []
    for c in data["channels"]:
        status, probe_result, file = c["status"], None, ""
        if c.get("probe"):
            ok, file = run_probe(c["probe"], release, http)
            probe_result = "ok" if ok else ("missing" if ok is False else "unknown")
            if ok and status == "soon":
                status = "available"
            elif ok is None:
                warn(f"{c['id']}: could not check the probe, keeping the declared status ({status})")
        steps = [dict(s) for s in c.get("steps", [])]
        if any("{file}" in s["cmd"] for s in steps):
            if file and SAFE_FILE_RE.match(file):
                for s in steps:
                    s["cmd"] = s["cmd"].replace("{file}", file)
            else:
                if status == "available":
                    warn(f"{c['id']}: its commands need a release file that is not there (or has an unsafe name); showing it as soon")
                status = "soon"
        item = {"id": c["id"], "status": status, "declared": c["status"], "os": c["os"], "title": c["title"],
                "probe": probe_result}
        if status == "available":
            item["steps"] = steps
            for key in ("note", "link"):
                if key in c:
                    item[key] = c[key]
        else:
            item["soon_note"] = c.get("soon_note") or {"en": "Coming soon.", "zh": "快好了。"}
        out.append(item)
    return out


# ------------------------------------------------------------------------------------------ network
class _Redirect(urllib.request.HTTPRedirectHandler):
    """Never hand the GitHub token to another host (a release asset redirects to a storage server)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            new.headers.pop("Authorization", None)
            new.unredirected_hdrs.pop("Authorization", None)
        return new


class Http:
    def __init__(self, token: str = "", sleep: Callable[[float], None] = time.sleep, opener: Any = None):
        self.token, self.sleep = token, sleep
        self.opener = opener or urllib.request.build_opener(_Redirect)

    def _request(self, url: str, accept: str, token: bool) -> tuple[Optional[int], bytes]:
        if urllib.parse.urlsplit(url).scheme != "https":
            raise SiteDataError(f"refusing a non-https address: {url}")
        headers = {"Accept": accept, "User-Agent": "zinc-site-data", "X-GitHub-Api-Version": "2022-11-28"}
        if token and self.token and urllib.parse.urlsplit(url).hostname == "api.github.com":
            headers["Authorization"] = f"Bearer {self.token}"
        last: Optional[int] = None
        for attempt in range(3):
            try:
                with self.opener.open(urllib.request.Request(url, headers=headers), timeout=25) as r:
                    return r.status, r.read(5_000_000)
            except urllib.error.HTTPError as e:
                last = e.code
                if e.code < 500:
                    return e.code, e.read(200_000)
            except (urllib.error.URLError, TimeoutError, OSError):
                last = None
            if attempt < 2:
                self.sleep(2 ** attempt)
        return last, b""

    def status(self, url: str, token: bool = True) -> Optional[int]:
        return self._request(url, "*/*", token)[0]

    def json(self, url: str, token: bool = True) -> Optional[Any]:
        """The parsed body; None for 404; SiteDataError for anything else that is not 200."""
        code, body = self._request(url, "application/vnd.github+json" if "github.com" in url else "application/json", token)
        if code == 404:
            return None
        if code != 200:
            raise SiteDataError(f"{url} answered {code if code is not None else 'nothing (network error)'}")
        try:
            return json.loads(body)
        except ValueError as e:
            raise SiteDataError(f"{url} did not return JSON: {e}") from e

    def text(self, url: str) -> str:
        code, body = self._request(url, "application/octet-stream", True)
        if code != 200:
            raise SiteDataError(f"{url} answered {code if code is not None else 'nothing (network error)'}")
        return body.decode("utf-8", "replace")


# ------------------------------------------------------------------------------------------ facts and assembly
def count_settings(root: Path = ROOT) -> int:
    text = (root / "zinc" / "options.py").read_text(encoding="utf-8")
    return len(re.findall(r'^\s*_o\("', text, flags=re.M))


def python_floor(root: Path = ROOT) -> str:
    m = re.search(r'^requires-python\s*=\s*"[>=~ ]*(\d+\.\d+)', (root / "pyproject.toml").read_text(encoding="utf-8"), flags=re.M)
    return m.group(1) if m else ""


def read_ci_summary(raw: dict[str, Any], http: Http, repo: str, warn: Callable[[str], None]) -> Optional[dict[str, Any]]:
    """The release's ci-summary.json, cleaned, or None. Never stops the deploy: a page without the section beats no page."""
    tag = str(raw.get("tag_name") or "")
    asset = next((a for a in raw.get("assets", []) if a.get("name") == SUMMARY_NAME and isinstance(a.get("url"), str)), None)
    if asset is None:
        warn(f"release {tag} has no {SUMMARY_NAME}; the page shows no 'what the release run checked' section")
        return None
    try:
        clean, why = clean_ci_summary(json.loads(http.text(asset["url"])), tag, repo)
    except (SiteDataError, ValueError) as e:
        clean, why = None, str(e)
    if clean is None:
        warn(f"release {tag}: {SUMMARY_NAME} was not used ({why})")
    return clean


def fetch_all(repo: str, http: Http, warn: Callable[[str], None]) -> dict[str, Any]:
    info = http.json(f"https://api.github.com/repos/{repo}")
    if info is None:
        raise SiteDataError(f"repository {repo} not found (is it public? is the name right?)")
    raw = http.json(f"https://api.github.com/repos/{repo}/releases/latest")
    release, ci = None, None
    if raw:
        sums: dict[str, str] = {}
        sums_asset = next((a for a in raw.get("assets", []) if a.get("name") == "SHA256SUMS.txt"), None)
        if sums_asset:
            sums = parse_sums(http.text(sums_asset["url"]))
        else:
            warn(f"release {raw.get('tag_name')} has no SHA256SUMS.txt; its files are listed without checksums")
        release = build_release(raw, sums, repo)
        ci = read_ci_summary(raw, http, repo, warn)
    pypi = None
    try:
        data = http.json(f"https://pypi.org/pypi/{PYPI_NAME}/json", token=False)
        version = (data or {}).get("info", {}).get("version")
        if isinstance(version, str) and re.fullmatch(r"[0-9A-Za-z.+!_-]{1,40}", version):
            pypi = {"version": version, "url": f"https://pypi.org/project/{PYPI_NAME}/"}
    except SiteDataError as e:
        warn(f"PyPI: {e}; leaving its version out")
    stars = info.get("stargazers_count")
    return {"stars": stars if isinstance(stars, int) and stars >= 0 else None, "release": release, "pypi": pypi, "ci": ci}


def build_site(repo: str, channels_data: dict[str, Any], fetched: dict[str, Any], http: Http, now: str,
               warn: Callable[[str], None], root: Path = ROOT) -> dict[str, Any]:
    return {"schema": 1, "generated": now, "repo": repo, "stars": fetched["stars"], "pypi": fetched["pypi"],
            "release": fetched["release"], "ci": fetched.get("ci"),
            "facts": {"settings": count_settings(root), "python": python_floor(root)},
            "channels": resolve_channels(channels_data, fetched["release"], http, warn)}


def validate_site(site: Any, repo: str) -> list[str]:
    """What the browser relies on. Checked before the file is written, and by the tests on the committed placeholder."""
    if not isinstance(site, dict) or site.get("schema") != 1:
        return ["site.json must be an object with schema 1"]
    problems = []
    if site.get("repo") != repo:
        problems.append("repo does not match")
    rel = site.get("release")
    if rel is not None:
        if not (isinstance(rel, dict) and inside_repo(rel.get("url"), repo) and rel.get("tag")):
            problems.append("release needs a tag and a url inside the repository")
        for a in (rel or {}).get("assets", []):
            if not inside_repo(a.get("url"), repo):
                problems.append(f"asset {a.get('name')!r} links outside the repository")
            if a.get("sha256") is not None and not SHA_RE.match(str(a["sha256"])):
                problems.append(f"asset {a.get('name')!r} has a malformed sha256")
    for key in ("stars",):
        if site.get(key) is not None and not isinstance(site[key], int):
            problems.append(f"{key} must be a number or null")
    if site.get("ci") is not None:
        tag = (rel or {}).get("tag") if isinstance(rel, dict) else None
        clean, why = clean_ci_summary(site["ci"], tag or "", repo)
        if clean is None:
            problems.append(f"ci is not usable: {why}")
        elif clean != site["ci"]:
            problems.append("ci holds something the page does not use")
    for c in site.get("channels", []):
        if not (isinstance(c, dict) and ID_RE.match(str(c.get("id"))) and c.get("status") in STATUSES):
            problems.append(f"bad channel: {c!r}")
    return problems


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "zien0709/zinc"))
    ap.add_argument("--channels", default=str(ROOT / "docs" / "data" / "channels.json"))
    ap.add_argument("--out", default=str(ROOT / "docs" / "data" / "site.json"))
    ap.add_argument("--check", action="store_true", help="only validate channels.json, no network")
    ap.add_argument("--offline", action="store_true", help="no network: write a 'no release yet' file")
    ap.add_argument("--now", default="", help="timestamp to record (tests)")
    a = ap.parse_args(argv)
    if not REPO_RE.match(a.repo):
        print(f"error: {a.repo!r} is not owner/name", file=sys.stderr)
        return 2
    try:
        channels_data = json.loads(Path(a.channels).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"error: cannot read {a.channels}: {e}", file=sys.stderr)
        return 1
    problems = validate_channels(channels_data)
    if problems:
        for p in problems:
            print(f"::error file={a.channels}::{p}" if os.environ.get("GITHUB_ACTIONS") else f"error: {p}", file=sys.stderr)
        return 1
    if a.check:
        print(f"{a.channels}: ok ({len(channels_data['channels'])} channels)")
        return 0

    def warn(msg: str) -> None:
        print(f"::warning::{msg}" if os.environ.get("GITHUB_ACTIONS") else f"warning: {msg}", file=sys.stderr)

    now = a.now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    http = Http(os.environ.get("GITHUB_TOKEN", ""))
    try:
        fetched = ({"stars": None, "release": None, "pypi": None} if a.offline else fetch_all(a.repo, http, warn))
        if a.offline:
            http = Http()
            http.status = lambda url, token=True: None            # type: ignore[method-assign]
        site = build_site(a.repo, channels_data, fetched, http, now, warn)
    except SiteDataError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    problems = validate_site(site, a.repo)
    if problems:
        print("error: the generated site.json is not valid:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(site, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out)
    rel = site["release"]
    print(f"{out}: release {rel['tag'] if rel else 'none yet'}, {len(rel['assets']) if rel else 0} file(s), "
          f"stars {site['stars']}, pypi {(site['pypi'] or {}).get('version', '-')}, "
          f"channels {[(c['id'], c['status']) for c in site['channels']]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
