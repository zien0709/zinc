"""tools/site_data.py: what the website learns at deploy time (release files and checksums, PyPI version, install channels
and their probes). The network is replaced by a table of canned answers; nothing here touches the internet."""
from __future__ import annotations

import copy
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import site_data  # noqa: E402

CHANNELS_FILE = ROOT / "docs" / "data" / "channels.json"
REPO = "zien0709/zinc"
DL = f"https://github.com/{REPO}/releases/download/v1.0.0/"
H = "ab" * 32


class FakeHttp(site_data.Http):
    """Answers from a table; records every request as (url, whether the token may be sent)."""

    def __init__(self, routes=None, token=""):
        super().__init__(token, sleep=lambda s: None)
        self.routes, self.calls = routes or {}, []

    def _request(self, url, accept, token):
        self.calls.append((url, token))
        answer = self.routes.get(url, (404, b""))
        if isinstance(answer, Exception):
            raise answer
        return answer


def good_channels():
    return json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))


def one(**over):
    c = {"id": "brew", "status": "available", "os": ["macos"], "title": {"en": "Homebrew", "zh": "Homebrew"},
         "steps": [{"cmd": "brew install zinc"}]}
    c.update(over)
    return {"schema": 1, "channels": [c]}


def problems_of(data):
    return "\n".join(site_data.validate_channels(data))


# ------------------------------------------------------------------ files
@pytest.mark.parametrize("name,expect", [
    ("zinc-linux-x64", dict(os="linux", arch="x64", kind="binary", tool="pyinstaller", experimental=False)),
    ("zinc-windows-x64.exe", dict(os="windows", arch="x64", kind="binary", tool="pyinstaller", experimental=False)),
    ("zinc-macos-arm64", dict(os="macos", arch="arm64", kind="binary", experimental=False)),
    ("zinc-linux-x64-folder.zip", dict(os="linux", kind="folder", tool="pyinstaller", experimental=False)),
    ("zinc-macos-arm64-folder.zip", dict(os="macos", kind="folder")),
    ("zinc-linux-arm64", dict(os="linux", arch="arm64", kind="binary", experimental=True)),
    ("zinc-nuitka-windows-x64.exe", dict(os="windows", kind="binary", tool="nuitka", experimental=True)),
    ("zinc-nuitka-linux-x64-folder.zip", dict(os="linux", kind="folder", tool="nuitka", experimental=True)),
    ("zinc_0.1.0_amd64.deb", dict(os="linux", arch="x64", kind="deb")),
    ("zinc-0.1.0.aarch64.rpm", dict(os="linux", arch="arm64", kind="rpm")),
    ("zinc.msi", dict(os="windows", kind="msi")),
    ("zinc-setup.exe", dict(os="windows", kind="installer")),
    ("zinc.dmg", dict(os="macos", kind="installer")),
    ("SHA256SUMS.txt", dict(kind="checksums", os="")),
    ("REPORT.md", dict(kind="report")),
    ("sbom.cdx.json", dict(kind="sbom")),
    ("zinc_link-0.1.0-py3-none-any.whl", dict(kind="package")),
    ("zinc-link-0.1.0.tar.gz", dict(kind="package")),
    ("zinc-reports.zip", dict(kind="other", os="")),
    ("zinc-linux-x64.sig", dict(kind="other")),
])
def test_asset_names_are_classified(name, expect):
    got = site_data.classify_asset(name)
    assert {k: got[k] for k in expect} == expect


def test_the_asset_names_ci_produces_are_all_understood():
    """The names tools/ci_plan.py promises must each map to a real system, so the site can offer them."""
    import ci_plan
    plan = ci_plan.plan({"EVENT": "push", "REF": "refs/tags/v1.0.0", "EXTRA_ARM": "true"})
    assert plan["expected_assets"]
    for name in plan["expected_assets"]:
        got = site_data.classify_asset(name)
        assert got["os"] in ("linux", "windows", "macos") and got["kind"] in ("binary", "folder"), name
        assert got["experimental"] == (name.startswith("zinc-nuitka-") or "arm64" in name and "linux" in name), name


def test_parse_sums_reads_what_sha256sum_writes():
    text = f"{H}  zinc-linux-x64\n{H.upper()} *zinc windows.exe\nnot a checksum line\n{'cd' * 31}  short\n\n"
    assert site_data.parse_sums(text) == {"zinc-linux-x64": H, "zinc windows.exe": H}


def rel(assets, **over):
    r = {"tag_name": "v1.0.0", "name": "zinc v1.0.0", "html_url": f"https://github.com/{REPO}/releases/tag/v1.0.0",
         "published_at": "2026-11-27T03:00:00Z", "prerelease": False, "assets": assets}
    r.update(over)
    return r


def asset(name, size=1000, url=None):
    return {"name": name, "size": size, "browser_download_url": url or DL + name, "url": f"https://api.github.com/x/{name}"}


def test_build_release_attaches_checksums_and_orders_the_main_file_first():
    out = site_data.build_release(rel([asset("REPORT.md"), asset("zinc-nuitka-linux-x64"), asset("zinc-linux-x64-folder.zip"),
                                       asset("zinc_1.0.0_amd64.deb"), asset("zinc-linux-x64"), asset("SHA256SUMS.txt")]),
                                  {"zinc-linux-x64": H}, REPO)
    names = [a["name"] for a in out["assets"]]
    assert names[:3] == ["zinc-linux-x64", "zinc_1.0.0_amd64.deb", "zinc-linux-x64-folder.zip"]
    by = {a["name"]: a for a in out["assets"]}
    assert by["zinc-linux-x64"]["sha256"] == H and by["zinc_1.0.0_amd64.deb"]["sha256"] is None
    assert names.index("zinc-nuitka-linux-x64") > names.index("zinc-linux-x64-folder.zip")      # experimental builds sort after every normal one
    assert out["tag"] == "v1.0.0" and out["published"].startswith("2026-11-27") and out["prerelease"] is False


def test_build_release_drops_files_that_link_outside_the_repository():
    evil = asset("zinc-linux-x64", url="https://evil.example/zinc-linux-x64")
    sneaky = asset("zinc-macos-arm64", url=f"https://github.com/{REPO}-fork/releases/download/v1/zinc-macos-arm64")
    ok = asset("zinc-windows-x64.exe")
    out = site_data.build_release(rel([evil, sneaky, ok, {"name": 5}, {"name": "x"}]), {}, REPO)
    assert [a["name"] for a in out["assets"]] == ["zinc-windows-x64.exe"]


@pytest.mark.parametrize("tail", ["../../evil/x", "./../x", "%2e%2e/%2e%2e/evil/x", "%2E%2e/x", "a/../../../evil", "a/..", "a/../", "a/.%2e/x",
                                   "a/%2e./x", "a/..?x=1", "a/..#x", "a b", "a\\b", "a\nb", "a\x00b", "x<y", 'x"y', "x'y"])
def test_a_link_cannot_climb_out_of_the_repository_with_dot_segments_or_odd_characters(tail):
    """github.com/<repo>/../../other/x is another repository once a browser has resolved it."""
    url = f"https://github.com/{REPO}/releases/download/v1/{tail}"
    assert not site_data.inside_repo(url, REPO), url
    assert site_data.build_release(rel([asset("zinc-linux-x64", url=url)]), {}, REPO)["assets"] == []
    site = {"schema": 1, "repo": REPO, "release": {"tag": "v1", "url": url, "assets": []}, "channels": []}
    assert any("inside the repository" in p for p in site_data.validate_site(site, REPO))
    site["release"] = {"tag": "v1", "url": f"https://github.com/{REPO}/releases/tag/v1", "assets": [{"name": "a", "url": url}]}
    assert any("outside the repository" in p for p in site_data.validate_site(site, REPO))


@pytest.mark.parametrize("tail", ["releases/download/v1/zinc.linux.x64", "releases/download/v1/a..b", "releases/download/v1/..hidden",
                                   "releases/download/v1/x.", "releases/download/v1/zinc_0.1.0_amd64.deb", "releases/tag/v1.0.0"])
def test_ordinary_file_names_with_dots_are_still_inside_the_repository(tail):
    assert site_data.inside_repo(f"https://github.com/{REPO}/{tail}", REPO), tail


@pytest.mark.parametrize("url", [None, 5, "", "http://github.com/{r}/x", "https://github.com.evil.example/{r}/x", "https://github.com/{r}-fork/x",
                                  "https://github.com/{r}", "https://user@github.com/{r}/x", "https://github.com/other/{r}/x"])
def test_only_plain_https_links_below_the_repository_count_as_inside(url):
    url = url.format(r=REPO) if isinstance(url, str) else url
    assert not site_data.inside_repo(url, REPO), url


# ------------------------------------------------------------------ what the release run measured (ci-summary.json)
def good_summary(**over):
    d = {"schema": 1, "tag": "v1.0.0", "commit": "abcdef123456", "run_url": f"https://github.com/{REPO}/actions/runs/123456",
         "generated": "2026-11-27T03:00:00Z", "overall": "warnings", "areas": [
             {"id": "tests", "verdict": "ok", "facts": {"runs": 4100, "failed": 0, "jobs": 14, "missing_jobs": 0, "coverage": 93.4}},
             {"id": "package", "verdict": "ok", "facts": {"wheel": True, "sdist": True, "smoke_ok": True}},
             {"id": "executables", "verdict": "warn", "facts": {"ok": 4, "expected": 5, "failed": 0, "warnings": 1}},
             {"id": "mutation", "verdict": "ok", "facts": {"caught": 177, "total": 177, "survivors": 0}},
             {"id": "live", "verdict": "skip", "facts": {}},
             {"id": "security", "verdict": "ok", "facts": {"bandit": {"high": 0, "medium": 0, "low": 3},
                                                          "pip_audit": {"vulnerable": 0, "packages": 21}, "python_floor": "3.10", "sbom": True}}]}
    d.update(over)
    return d


def clean(data, tag="v1.0.0"):
    return site_data.clean_ci_summary(data, tag, REPO)


def test_a_good_summary_comes_through_unchanged():
    got, why = clean(good_summary())
    assert why == "" and got == good_summary()


@pytest.mark.parametrize("data,fragment", [
    (None, "schema 1"), ([], "schema 1"), ("x", "schema 1"), ({"schema": 2}, "schema 1"),
    (good_summary(tag="v0.9.0"), "not 'v1.0.0'"), (good_summary(tag=""), "not 'v1.0.0'"), ({**good_summary(), "tag": None}, "not 'v1.0.0'"),
    (good_summary(overall="great"), "overall"), (good_summary(overall=None), "overall"),
    (good_summary(areas="all fine"), "list of areas"), (good_summary(areas=[]), "no usable area"),
    (good_summary(areas=[{"id": "tests", "verdict": "excellent"}]), "no usable area"),
    (good_summary(areas=[{"id": "astrology", "verdict": "ok"}]), "no usable area"), (good_summary(areas=[None, 5, "x"]), "no usable area"),
])
def test_a_summary_that_is_not_about_this_release_or_not_well_formed_is_not_used(data, fragment):
    got, why = clean(data)
    assert got is None and fragment in why, why


def test_a_summary_of_another_release_is_never_shown_next_to_this_ones_downloads():
    assert clean(good_summary(tag="v1.0.1"), tag="v1.0.0")[0] is None
    assert clean(good_summary(), tag="")[0] is None


def test_only_known_areas_are_kept_once_each_and_unknown_things_are_dropped():
    data = good_summary()
    data["areas"] = data["areas"] + [{"id": "tests", "verdict": "bad", "facts": {"runs": 1}}, {"id": "evil", "verdict": "ok"}]
    data["note"], data["areas"][0]["motto"] = "<script>", "<b>"
    got, _ = clean(data)
    assert [a["id"] for a in got["areas"]] == ["tests", "package", "executables", "mutation", "live", "security"]
    assert got["areas"][0]["verdict"] == "ok" and "note" not in got and "motto" not in got["areas"][0]


@pytest.mark.parametrize("bad", [-1, 10**9, 1.5, "7", None, True, [], {}])
def test_a_malformed_count_is_left_out_so_the_page_says_less_instead_of_something_wrong(bad):
    data = good_summary()
    data["areas"][0]["facts"] = {"runs": bad, "failed": 0, "jobs": 14, "missing_jobs": 0, "coverage": 93.4}
    got, _ = clean(data)
    assert "runs" not in got["areas"][0]["facts"] and got["areas"][0]["facts"]["failed"] == 0


@pytest.mark.parametrize("bad", [-0.1, 100.1, "93", True, [], float("inf") * 0 + 1000])
def test_coverage_must_be_a_percentage(bad):
    data = good_summary()
    data["areas"][0]["facts"]["coverage"] = bad
    assert "coverage" not in clean(data)[0]["areas"][0]["facts"]


def test_a_missing_coverage_is_fine_and_a_zero_is_kept():
    data = good_summary()
    data["areas"][0]["facts"]["coverage"] = None
    assert clean(data)[0]["areas"][0]["facts"]["coverage"] is None
    data["areas"][0]["facts"]["coverage"] = 0
    assert clean(data)[0]["areas"][0]["facts"]["coverage"] == 0


def test_security_facts_are_checked_one_by_one():
    data = good_summary()
    data["areas"][5]["facts"] = {"bandit": {"high": 0, "medium": "many", "low": 3}, "pip_audit": {"vulnerable": 2, "packages": 21},
                                 "pip_audit_floor": "none", "python_floor": "3.10; rm -rf", "sbom": "yes", "extra": 1}
    assert clean(data)[0]["areas"][5]["facts"] == {"pip_audit": {"vulnerable": 2, "packages": 21}}
    data["areas"][5]["facts"] = {"python_floor": "3.9", "sbom": True}
    assert clean(data)[0]["areas"][5]["facts"] == {"python_floor": "3.9", "sbom": True}


@pytest.mark.parametrize("field,bad", [("commit", "<img>"), ("commit", "XYZ"), ("commit", "abc"), ("commit", 5), ("generated", "yesterday"),
                                        ("generated", "2026-11-27"), ("run_url", "https://evil.example/actions/runs/1"),
                                        ("run_url", f"https://github.com/{REPO}/actions/runs/../../x"), ("run_url", f"https://github.com/{REPO}/pull/1"),
                                        ("run_url", f"https://github.com/{REPO}-fork/actions/runs/1"), ("run_url", "javascript:alert(1)"),
                                        ("run_url", f"https://github.com/{REPO}/actions/runs/12 34")])
def test_the_commit_time_and_run_link_are_kept_only_in_their_exact_shape(field, bad):
    got, _ = clean(good_summary(**{field: bad}))
    assert got is not None and got[field] == "", (field, bad)


def summary_routes(summary_body, name=site_data.SUMMARY_NAME):
    release = rel([asset("zinc-linux-x64"), asset("SHA256SUMS.txt"), asset(name)])
    r = routes(release, sums=f"{H}  zinc-linux-x64\n")
    r[f"https://api.github.com/x/{name}"] = summary_body
    return r


def test_fetch_all_reads_the_summary_that_belongs_to_the_release():
    got, warns = fetch(FakeHttp(summary_routes((200, json.dumps(good_summary()).encode()))))
    assert got["ci"] == good_summary() and warns == []


@pytest.mark.parametrize("answer,fragment", [
    ((200, b"<html>not json"), "was not used"), ((200, b"[]"), "schema 1"), ((404, b""), "answered 404"),
    ((500, b""), "answered 500"), ((None, b""), "network error"),
    ((200, json.dumps(good_summary(tag="v0.0.1")).encode()), "not 'v1.0.0'"),
])
def test_a_summary_that_cannot_be_used_only_costs_the_section_never_the_deploy(answer, fragment):
    got, warns = fetch(FakeHttp(summary_routes(answer)))
    assert got["ci"] is None and got["release"] is not None
    assert len(warns) == 1 and "ci-summary.json was not used" in warns[0] and fragment in warns[0], warns


def test_the_summary_file_is_not_offered_as_a_download():
    out = site_data.build_release(rel([asset("ci-summary.json"), asset("zinc-linux-x64")]), {}, REPO)
    kinds = {a["name"]: a["kind"] for a in out["assets"]}
    assert kinds["ci-summary.json"] == "ci-summary"


def test_the_token_goes_only_to_the_github_api_when_the_summary_is_fetched():
    http = FakeHttp(summary_routes((200, json.dumps(good_summary()).encode())), token="t0ken")
    fetch(http)
    assert [u for u, tok in http.calls if "ci-summary" in u] == ["https://api.github.com/x/ci-summary.json"]


def valid_site(**over):
    release = site_data.build_release(rel([asset("zinc-linux-x64")]), {}, REPO)
    site = {"schema": 1, "repo": REPO, "stars": 1, "release": release, "ci": good_summary(), "channels": []}
    site.update(over)
    return site


def test_a_site_with_a_clean_summary_validates():
    assert site_data.validate_site(valid_site(), REPO) == []
    assert site_data.validate_site(valid_site(ci=None), REPO) == []


@pytest.mark.parametrize("ci", [good_summary(tag="v9"), {"schema": 1}, "text", good_summary(overall="x"),
                                {**good_summary(), "extra": "<script>"}, {**good_summary(), "run_url": "https://evil.example/"}])
def test_a_site_whose_summary_is_not_clean_is_refused_before_it_is_written(ci):
    assert any("ci " in p for p in site_data.validate_site(valid_site(ci=ci), REPO)), ci


def test_a_summary_without_a_release_is_refused():
    assert site_data.validate_site(valid_site(release=None), REPO)


def test_build_release_keeps_only_whole_number_sizes():
    out = site_data.build_release(rel([asset("zinc-linux-x64", size="big")]), {}, REPO)
    assert out["assets"][0]["size"] is None


# ------------------------------------------------------------------ channels.json
def test_the_shipped_channels_file_is_valid():
    assert site_data.validate_channels(good_channels()) == []


@pytest.mark.parametrize("mutate,fragment", [
    (lambda d: d.update(schema=2), '"schema" must be 1'),
    (lambda d: d.update(channels="x"), '"channels" must be a list'),
    (lambda d: d["channels"][0].update(statuss="x"), "unknown key 'statuss'"),
    (lambda d: d["channels"][0].update(id="A!"), '"id" must be'),
    (lambda d: d["channels"][0].update(status="maybe"), '"status" must be'),
    (lambda d: d["channels"][0].update(os=[]), '"os" must be'),
    (lambda d: d["channels"][0].update(os=["amiga"]), '"os" must be'),
    (lambda d: d["channels"][0].update(os=["linux", "linux"]), '"os" must be'),
    (lambda d: d["channels"][0].update(title={"en": "x"}), '"title" must be'),
    (lambda d: d["channels"][0].update(title={"en": "x" * 30, "zh": "x"}), '"title" must be'),
    (lambda d: d["channels"][0].update(steps=[{"cmd": ""}]), "steps[0] must be"),
    (lambda d: d["channels"][0].update(steps=[{"cmd": "x" * 501}]), "steps[0] must be"),
    (lambda d: d["channels"][0].update(steps=[{"cmd": "a\x07b"}]), "steps[0] must be"),
    (lambda d: d["channels"][0].update(steps=[{"cmd": "ok", "extra": 1}]), "steps[0] must be"),
    (lambda d: d["channels"][0].update(steps=[{"cmd": "ok", "note": {"en": "x"}}]), "steps[0].note"),
    (lambda d: d["channels"][0].update(steps=[{"cmd": "ok"}] * 9), "at most 8"),
    (lambda d: d["channels"][0].update(note={"en": "x"}), '"note" must be'),
    (lambda d: d["channels"][0].update(soon_note={"en": "x", "zh": ""}), '"soon_note" must be'),
    (lambda d: d["channels"][0].update(link={"url": "http://x.example/a", "label": {"en": "a", "zh": "b"}}), '"link" must be'),
    (lambda d: d["channels"][0].update(link={"url": "https://localhost/a", "label": {"en": "a", "zh": "b"}}), '"link" must be'),
    (lambda d: d["channels"][0].update(link={"url": "https://1.2.3.4/a", "label": {"en": "a", "zh": "b"}}), '"link" must be'),
    (lambda d: d["channels"][0].update(link={"url": "https://user@x.example/a", "label": {"en": "a", "zh": "b"}}), '"link" must be'),
    (lambda d: d["channels"][0].update(status="available", steps=[]), 'needs "steps" or a "link"'),
    (lambda d: d["channels"][0].update(status="soon"), 'needs a "soon_note"'),
    (lambda d: d["channels"][0].update(steps=[{"cmd": "x {file}"}]), "needs a probe"),
    (lambda d: d["channels"][0].update(steps=[{"cmd": "x {file}"}], probe={"type": "url", "url": "https://a.example/x"}), "needs a probe"),
    (lambda d: d["channels"][0].update(probe={"type": "ftp"}), "probe"),
    (lambda d: d["channels"][0].update(probe={"type": "winget", "id": "nodot"}), "winget probe"),
    (lambda d: d["channels"][0].update(probe={"type": "winget", "id": "A.b/../c"}), "winget probe"),
    (lambda d: d["channels"][0].update(probe={"type": "url", "url": "http://a.example/x"}), "url probe"),
    (lambda d: d["channels"][0].update(probe={"type": "url", "url": "https://127.0.0.1/x"}), "url probe"),
    (lambda d: d["channels"][0].update(probe={"type": "release-asset", "pattern": "../x"}), "release-asset probe"),
    (lambda d: d["channels"][0].update(probe={"type": "release-asset", "pattern": "*.deb", "x": 1}), "release-asset probe"),
    (lambda d: d["channels"].append(copy.deepcopy(d["channels"][0])), "duplicate id"),
    (lambda d: d["channels"].extend(copy.deepcopy(d["channels"][0]) | {"id": f"c{i}"} for i in range(12)), "more than 12"),
])
def test_a_wrong_channels_file_is_refused_with_a_reason(mutate, fragment):
    data = one()
    mutate(data)
    assert fragment in problems_of(data)


def test_valid_variations_are_accepted():
    ok = one(steps=[{"cmd": "line one\nline two", "note": {"en": "a", "zh": "b"}}], note={"en": "n", "zh": "n"},
             link={"url": "https://example.org/docs?a=1", "label": {"en": "Docs", "zh": "文件"}},
             probe={"type": "winget", "id": "Zien.zinc"})
    assert problems_of(ok) == ""
    assert problems_of(one(steps=[{"cmd": "sudo apt install ./{file}"}], probe={"type": "release-asset", "pattern": "zinc_*.deb"})) == ""
    assert problems_of(one(status="soon", steps=[], soon_note={"en": "later", "zh": "之後"},
                           probe={"type": "url", "url": "https://zien0709.github.io/zinc-apt/dists/stable/Release"})) == ""


def test_non_objects_are_refused_without_crashing():
    assert site_data.validate_channels([]) != []
    assert site_data.validate_channels({"schema": 1, "channels": ["x", 5, None]}) != []


# ------------------------------------------------------------------ probes
def deb_release():
    return site_data.build_release(rel([asset("zinc_1.0.0_amd64.deb"), asset("zinc-linux-x64")]), {}, REPO)


def test_release_asset_probe_matches_by_name_and_returns_the_first_sorted_match():
    release = site_data.build_release(rel([asset("zinc_2_amd64.deb"), asset("zinc_1_amd64.deb"), asset("x.rpm")]), {}, REPO)
    assert site_data.run_probe({"type": "release-asset", "pattern": "*.deb"}, release, FakeHttp()) == (True, "zinc_1_amd64.deb")
    assert site_data.run_probe({"type": "release-asset", "pattern": "*.msi"}, release, FakeHttp()) == (False, "")
    assert site_data.run_probe({"type": "release-asset", "pattern": "*.deb"}, None, FakeHttp()) == (False, "")
    assert site_data.run_probe({"type": "release-asset", "pattern": "*.DEB"}, release, FakeHttp()) == (False, "")      # case matters


def test_winget_probe_looks_in_the_right_folder_of_winget_pkgs():
    http = FakeHttp({"https://api.github.com/repos/microsoft/winget-pkgs/contents/manifests/z/Zien/zinc": (200, b"[]")}, token="t")
    assert site_data.run_probe({"type": "winget", "id": "Zien.zinc"}, None, http) == (True, "")
    assert site_data.run_probe({"type": "winget", "id": "Acme.Suite.Tool"}, None, http) == (False, "")
    assert http.calls[-1][0].endswith("/contents/manifests/a/Acme/Suite/Tool")


@pytest.mark.parametrize("code,expect", [(200, True), (404, False), (403, False), (301, False), (500, None), (503, None), (None, None)])
def test_probe_statuses(code, expect):
    http = FakeHttp({"https://apt.example.org/Release": (code, b"")})          # code None = the network never answered
    probe = {"type": "url", "url": "https://apt.example.org/Release"}
    assert site_data.run_probe(probe, None, http)[0] is expect


def test_a_url_probe_never_carries_the_github_token():
    http = FakeHttp({"https://apt.example.org/Release": (200, b"")}, token="secret")
    site_data.run_probe({"type": "url", "url": "https://apt.example.org/Release"}, None, http)
    assert http.calls == [("https://apt.example.org/Release", False)]


def resolve(data, release=None, http=None):
    warnings = []
    return site_data.resolve_channels(data, release, http or FakeHttp(), warnings.append), warnings


def test_a_soon_channel_becomes_available_by_itself_when_its_probe_passes():
    data = good_channels()
    out, warns = resolve(data, deb_release())
    deb = next(c for c in out if c["id"] == "deb")
    assert deb["status"] == "available" and deb["declared"] == "soon" and deb["probe"] == "ok"
    assert deb["steps"] == [{"cmd": "sudo apt install ./zinc_1.0.0_amd64.deb"}]
    assert "note" in deb and "soon_note" not in deb
    assert warns == []
    for other in (c for c in out if c["id"] != "deb"):
        assert other["status"] == "soon" and other["probe"] is None and "steps" not in other and other["soon_note"]


def test_without_the_file_the_channel_stays_soon_and_hides_its_commands():
    out, _ = resolve(good_channels(), None)
    deb = next(c for c in out if c["id"] == "deb")
    assert deb["status"] == "soon" and deb["probe"] == "missing" and "steps" not in deb


def test_a_declared_available_channel_whose_file_vanished_falls_back_to_soon_with_a_warning():
    data = good_channels()
    deb = next(c for c in data["channels"] if c["id"] == "deb")
    deb["status"] = "available"
    out, warns = resolve(data, None)
    assert next(c for c in out if c["id"] == "deb")["status"] == "soon"
    assert any("deb" in w for w in warns)


@pytest.mark.parametrize("bad", ["a b.deb", "x;rm -rf ~.deb", "$(id).deb", "a`b`.deb", "..\\x.deb", "é.deb", "x" * 130 + ".deb"])
def test_a_release_file_name_with_shell_characters_never_reaches_a_command(bad):
    release = site_data.build_release(rel([asset(bad)]), {}, REPO)
    out, _ = resolve(good_channels(), release)
    deb = next(c for c in out if c["id"] == "deb")
    assert deb["status"] == "soon" and "steps" not in deb


def test_an_unreachable_probe_keeps_what_was_declared_and_says_so():
    data = one(status="available", probe={"type": "url", "url": "https://apt.example.org/Release"})
    out, warns = resolve(data, None, FakeHttp({"https://apt.example.org/Release": (503, b"")}))
    assert out[0]["status"] == "available" and out[0]["probe"] == "unknown" and warns
    data["channels"][0].update(status="soon", soon_note={"en": "a", "zh": "b"})
    out, _ = resolve(data, None, FakeHttp({"https://apt.example.org/Release": (503, b"")}))
    assert out[0]["status"] == "soon"


def test_a_failed_probe_on_an_available_channel_does_not_take_it_down():
    data = one(status="available", probe={"type": "url", "url": "https://apt.example.org/Release"})
    out, _ = resolve(data, None, FakeHttp({"https://apt.example.org/Release": (404, b"")}))
    assert out[0]["status"] == "available" and out[0]["probe"] == "missing"


def test_resolved_channels_carry_only_what_the_browser_needs():
    data = one(note={"en": "n", "zh": "n"}, link={"url": "https://example.org/x", "label": {"en": "a", "zh": "b"}},
               soon_note={"en": "s", "zh": "s"})
    out, _ = resolve(data)
    assert set(out[0]) == {"id", "status", "declared", "os", "title", "probe", "steps", "note", "link"}
    data["channels"][0]["status"] = "soon"
    out, _ = resolve(data)
    assert set(out[0]) == {"id", "status", "declared", "os", "title", "probe", "soon_note"}


# ------------------------------------------------------------------ network behaviour
class Resp:
    def __init__(self, status, body):
        self.status, self._body = status, body

    def read(self, n=-1):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Opener:
    def __init__(self, *answers):
        self.answers, self.seen = list(answers), []

    def open(self, req, timeout=None):
        self.seen.append(req)
        a = self.answers.pop(0)
        if isinstance(a, BaseException):
            raise a
        return a


def http_error(code):
    import io
    return urllib.error.HTTPError("https://x", code, "m", {}, io.BytesIO(b"body"))


def test_the_token_goes_only_to_the_github_api():
    op = Opener(Resp(200, b"{}"), Resp(200, b"{}"), Resp(200, b"{}"))
    http = site_data.Http("tok", sleep=lambda s: None, opener=op)
    http.json("https://api.github.com/repos/a/b")
    http.json("https://pypi.org/pypi/x/json")
    http.status("https://apt.example.org/Release")
    assert op.seen[0].get_header("Authorization") == "Bearer tok"
    assert op.seen[1].get_header("Authorization") is None and op.seen[2].get_header("Authorization") is None


def test_no_token_means_no_authorization_header():
    op = Opener(Resp(200, b"{}"))
    site_data.Http("", opener=op).json("https://api.github.com/repos/a/b")
    assert op.seen[0].get_header("Authorization") is None


def test_plain_http_is_refused():
    with pytest.raises(site_data.SiteDataError, match="non-https"):
        site_data.Http(opener=Opener()).json("http://api.github.com/repos/a/b")


def test_a_redirect_to_another_host_drops_the_token_but_one_to_the_same_host_keeps_it():
    h = site_data._Redirect()
    req = urllib.request.Request("https://api.github.com/a", headers={"Authorization": "Bearer tok", "Accept": "x"})
    moved = h.redirect_request(req, None, 302, "Found", {}, "https://objects.example.net/blob?sig=1")
    assert moved.get_header("Authorization") is None and not moved.has_header("Authorization") and moved.get_header("Accept") == "x"
    same = h.redirect_request(req, None, 302, "Found", {}, "https://api.github.com/b")
    assert same.get_header("Authorization") == "Bearer tok"


def test_server_errors_are_retried_and_client_errors_are_not():
    sleeps = []
    op = Opener(http_error(502), urllib.error.URLError("reset"), Resp(200, b'{"a": 1}'))
    http = site_data.Http("", sleep=sleeps.append, opener=op)
    assert http.json("https://api.github.com/x") == {"a": 1}
    assert sleeps == [1, 2] and len(op.seen) == 3
    op = Opener(http_error(404))
    assert site_data.Http("", opener=op).json("https://api.github.com/x") is None and len(op.seen) == 1
    op = Opener(http_error(500), http_error(500), http_error(500))
    assert site_data.Http("", sleep=lambda s: None, opener=op).status("https://api.github.com/x") == 500
    assert len(op.seen) == 3


@pytest.mark.parametrize("answer", [http_error(403), http_error(429)])
def test_a_rate_limit_or_forbidden_answer_stops_the_build(answer):
    with pytest.raises(site_data.SiteDataError, match="answered"):
        site_data.Http("", opener=Opener(answer)).json("https://api.github.com/x")


def test_garbage_that_is_not_json_stops_the_build():
    with pytest.raises(site_data.SiteDataError, match="JSON"):
        site_data.Http("", opener=Opener(Resp(200, b"<html>"))).json("https://api.github.com/x")


def test_a_network_that_never_answers_is_reported_as_such():
    op = Opener(*[urllib.error.URLError("down")] * 3)
    with pytest.raises(site_data.SiteDataError, match="network error"):
        site_data.Http("", sleep=lambda s: None, opener=op).json("https://api.github.com/x")


# ------------------------------------------------------------------ fetch_all / build_site
API = f"https://api.github.com/repos/{REPO}"
PYPI = "https://pypi.org/pypi/zinc-link/json"


def routes(release=None, sums=None, stars=7, pypi=(200, b'{"info": {"version": "1.0.0"}}')):
    r = {API: (200, json.dumps({"stargazers_count": stars}).encode()), PYPI: pypi}
    if release is not None:
        r[f"{API}/releases/latest"] = (200, json.dumps(release).encode())
    if sums is not None:
        r["https://api.github.com/x/SHA256SUMS.txt"] = (200, sums.encode())
    return r


def fetch(http):
    warns = []
    return site_data.fetch_all(REPO, http, warns.append), warns


def test_fetch_all_for_a_repository_with_no_release_yet():
    got, warns = fetch(FakeHttp(routes()))
    assert got == {"stars": 7, "release": None, "ci": None, "pypi": {"version": "1.0.0", "url": "https://pypi.org/project/zinc-link/"}}
    assert warns == []


def test_fetch_all_reads_the_release_and_matches_checksums_to_files():
    release = rel([asset("zinc-linux-x64"), asset("SHA256SUMS.txt")])
    got, warns = fetch(FakeHttp(routes(release, sums=f"{H}  zinc-linux-x64\n")))
    files = {a["name"]: a for a in got["release"]["assets"]}
    assert files["zinc-linux-x64"]["sha256"] == H and files["SHA256SUMS.txt"]["kind"] == "checksums"
    assert warns == ["release v1.0.0 has no ci-summary.json; the page shows no 'what the release run checked' section"]


def test_a_release_without_a_checksum_file_is_listed_with_a_warning():
    got, warns = fetch(FakeHttp(routes(rel([asset("zinc-linux-x64")]))))
    assert got["release"]["assets"][0]["sha256"] is None
    assert any("SHA256SUMS" in w for w in warns)


def test_the_checksum_file_is_downloaded_through_the_api_url_not_the_public_one():
    http = FakeHttp(routes(rel([asset("SHA256SUMS.txt")]), sums=""))
    fetch(http)
    assert ("https://api.github.com/x/SHA256SUMS.txt", True) in http.calls


def test_a_missing_repository_stops_the_build():
    with pytest.raises(site_data.SiteDataError, match="not found"):
        site_data.fetch_all(REPO, FakeHttp({}), lambda m: None)


def test_github_failing_stops_the_build_but_pypi_failing_only_costs_the_version():
    r = routes()
    r[f"{API}/releases/latest"] = (500, b"")
    with pytest.raises(site_data.SiteDataError):
        site_data.fetch_all(REPO, FakeHttp(r), lambda m: None)
    got, warns = fetch(FakeHttp(routes(pypi=(500, b""))))
    assert got["pypi"] is None and any("PyPI" in w for w in warns)
    got, _ = fetch(FakeHttp(routes(pypi=(404, b""))))
    assert got["pypi"] is None                                      # not published yet is normal
    got, _ = fetch(FakeHttp(routes(pypi=(200, b'{"info": {"version": "1.0; rm -rf"}}'))))
    assert got["pypi"] is None                                      # a strange version string is not shown


@pytest.mark.parametrize("stars,expect", [(0, 0), (12, 12), (-1, None), ("12", None), (True, True)])
def test_star_counts(stars, expect):
    got, _ = fetch(FakeHttp(routes(stars=stars)))
    assert got["stars"] == expect


def test_build_site_has_every_field_the_page_reads():
    fetched, _ = fetch(FakeHttp(routes(rel([asset("zinc-linux-x64")]))))
    site = site_data.build_site(REPO, good_channels(), fetched, FakeHttp(), "2026-11-27T00:00:00Z", lambda m: None)
    assert set(site) == {"schema", "generated", "repo", "stars", "pypi", "release", "ci", "facts", "channels"}
    assert site["generated"] == "2026-11-27T00:00:00Z" and site["facts"] == {"settings": site_data.count_settings(), "python": "3.10"}
    assert site_data.validate_site(site, REPO) == []


def test_the_settings_count_is_the_real_number_of_settings():
    from zinc import options
    assert site_data.count_settings() == len(options.OPTIONS)
    assert site_data.python_floor() == "3.10"


def test_validate_site_catches_what_would_break_or_mislead_the_page():
    base = {"schema": 1, "repo": REPO, "stars": None, "release": None, "channels": []}
    assert site_data.validate_site(base, REPO) == []
    assert site_data.validate_site({**base, "repo": "x/y"}, REPO)
    assert site_data.validate_site({**base, "schema": 2}, REPO)
    assert site_data.validate_site({**base, "stars": "5"}, REPO)
    assert site_data.validate_site({**base, "channels": [{"id": "A", "status": "soon"}]}, REPO)
    assert site_data.validate_site({**base, "channels": [{"id": "ok-id", "status": "live"}]}, REPO)
    good = {"tag": "v1", "url": f"https://github.com/{REPO}/releases/tag/v1",
            "assets": [{"name": "a", "url": DL + "a", "sha256": H}]}
    assert site_data.validate_site({**base, "release": good}, REPO) == []
    bad_url = {**good, "assets": [{"name": "a", "url": "https://evil.example/a", "sha256": None}]}
    assert any("outside" in p for p in site_data.validate_site({**base, "release": bad_url}, REPO))
    bad_sha = {**good, "assets": [{"name": "a", "url": DL + "a", "sha256": "xyz"}]}
    assert any("sha256" in p for p in site_data.validate_site({**base, "release": bad_sha}, REPO))
    assert site_data.validate_site({**base, "release": {**good, "url": "https://evil.example/"}}, REPO)
    assert site_data.validate_site({**base, "release": {**good, "tag": ""}}, REPO)


# ------------------------------------------------------------------ the command line
def run_main(tmp_path, monkeypatch, *args, channels=None, env=None):
    ch = tmp_path / "channels.json"
    ch.write_text(json.dumps(channels if channels is not None else good_channels()), encoding="utf-8")
    out = tmp_path / "out" / "site.json"
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    rc = site_data.main(["--channels", str(ch), "--out", str(out), "--repo", REPO, *args])
    return rc, out


def test_check_mode_validates_without_network_or_output(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(site_data, "Http", lambda *a, **k: pytest.fail("--check must not touch the network"))
    rc, out = run_main(tmp_path, monkeypatch, "--check")
    assert rc == 0 and not out.exists() and "ok (3 channels)" in capsys.readouterr().out


def test_a_bad_channels_file_fails_with_every_problem_listed(tmp_path, monkeypatch, capsys):
    bad = one(status="maybe", os=[])
    rc, _ = run_main(tmp_path, monkeypatch, "--check", channels=bad)
    err = capsys.readouterr().err
    assert rc == 1 and '"status" must be' in err and '"os" must be' in err


def test_in_github_actions_problems_become_error_annotations(tmp_path, monkeypatch, capsys):
    rc, _ = run_main(tmp_path, monkeypatch, "--check", channels=one(status="maybe"), env={"GITHUB_ACTIONS": "true"})
    assert rc == 1 and capsys.readouterr().err.startswith("::error file=")


def test_unreadable_channels_file_is_an_error(tmp_path, capsys):
    rc = site_data.main(["--channels", str(tmp_path / "nope.json"), "--out", str(tmp_path / "o.json"), "--check"])
    assert rc == 1 and "cannot read" in capsys.readouterr().err
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    assert site_data.main(["--channels", str(tmp_path / "bad.json"), "--check"]) == 1


@pytest.mark.parametrize("repo", ["nope", "a/b/c", "a b/c", "../x", "a/..", "a/.", "-/x", "", "a/b?x=1", "a/b#c"])
def test_a_malformed_repo_name_is_refused(tmp_path, capsys, repo):
    assert site_data.main([f"--repo={repo}", "--check"]) == 2


def test_offline_writes_a_valid_no_release_file_atomically(tmp_path, monkeypatch):
    monkeypatch.setattr(site_data, "Http", lambda *a, **k: FakeHttp())
    rc, out = run_main(tmp_path, monkeypatch, "--offline", "--now", "2026-01-01T00:00:00Z")
    site = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 0 and site["release"] is None and site["generated"] == "2026-01-01T00:00:00Z"
    assert [c["status"] for c in site["channels"]] == ["soon"] * 3
    assert list(out.parent.iterdir()) == [out]                       # no .tmp left behind


def test_the_committed_placeholder_is_what_offline_produces(tmp_path, monkeypatch):
    monkeypatch.setattr(site_data, "Http", lambda *a, **k: FakeHttp())
    ch = ROOT / "docs" / "data" / "channels.json"
    out = tmp_path / "site.json"
    assert site_data.main(["--channels", str(ch), "--out", str(out), "--offline", "--now", "x"]) == 0
    fresh = json.loads(out.read_text(encoding="utf-8"))
    committed = json.loads((ROOT / "docs" / "data" / "site.json").read_text(encoding="utf-8"))
    fresh["generated"] = None
    assert fresh == committed, "docs/data/site.json is stale: run  python tools/site_data.py --offline  and set generated to null"


def test_a_full_run_with_a_release_writes_files_and_probes_channels(tmp_path, monkeypatch, capsys):
    release = rel([asset("zinc-linux-x64"), asset("zinc_1.0.0_amd64.deb"), asset("SHA256SUMS.txt")])
    fake = FakeHttp(routes(release, sums=f"{H}  zinc-linux-x64\n"))
    monkeypatch.setattr(site_data, "Http", lambda token="": fake)
    rc, out = run_main(tmp_path, monkeypatch, "--now", "2026-11-27T00:00:00Z", env={"GITHUB_TOKEN": "tok"})
    site = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 0
    assert site["release"]["tag"] == "v1.0.0" and site["stars"] == 7 and site["pypi"]["version"] == "1.0.0"
    assert {c["id"]: c["status"] for c in site["channels"]} == {"apt": "soon", "deb": "available", "winget": "soon"}
    printed = capsys.readouterr().out
    assert "release v1.0.0" in printed and "3 file(s)" in printed


def test_a_github_failure_exits_nonzero_and_leaves_the_old_file_alone(tmp_path, monkeypatch, capsys):
    fake = FakeHttp({API: (500, b"")})
    monkeypatch.setattr(site_data, "Http", lambda token="": fake)
    ch = tmp_path / "channels.json"
    ch.write_text(json.dumps(good_channels()), encoding="utf-8")
    out = tmp_path / "site.json"
    out.write_text("OLD", encoding="utf-8")
    assert site_data.main(["--channels", str(ch), "--out", str(out), "--repo", REPO]) == 1
    assert out.read_text(encoding="utf-8") == "OLD" and "error:" in capsys.readouterr().err


@pytest.mark.parametrize("repo", ["zien0709/zinc", "Some-Org/my_repo.v2", "a/b"])
def test_real_looking_repository_names_are_accepted(repo):
    assert site_data.REPO_RE.match(repo)


@pytest.mark.parametrize("break_it, says", [
    (lambda c: c[0]["items"].__delitem__(slice(4, None)), "5 or 6 items"),
    (lambda c: c[1]["items"][0].__setitem__("id", c[0]["items"][0]["id"]), "used twice"),
    (lambda c: c[2]["items"][0]["text"].__setitem__("zh", " "), "both languages"),
    (lambda c: c[3].pop("hook"), "both languages"),
])
def test_a_broken_chapter_list_is_refused_by_the_build(tmp_path, break_it, says):
    import json
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "tools"))
    import sync_docs
    data = json.loads((root / "docs" / "data" / "missions.json").read_text(encoding="utf-8"))
    break_it(data["chapters"])
    (tmp_path / "docs" / "data").mkdir(parents=True)
    (tmp_path / "docs" / "data" / "missions.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(sync_docs.SyncError, match=says):
        sync_docs.load_missions(tmp_path)
