"""Keep the project lists of the profile README short, uniform and current.

Between the BUILDING markers every project is one bullet:

    - **[Name](live page)**: one short sentence. <sub>[about](landing page) · [code](https://github.com/...#readme)</sub>

A new project may also be added in the old form (a Source badge, a long text, several links): this script
rewrites it to the form above. The page once grew to 105 KB because every update added a sentence; details
belong on the landing page and in the project's own README.

What it does, and nothing else:
  1. tidies every bullet between the markers (never adds, removes or reorders one);
  2. writes the names of a group's projects behind its title, so a closed group still shows what is in it;
  3. fills the line between the RELEASES markers with the newest numbered releases of the listed repos.

"about" comes from .github/landing.json (a copy of https://juw12.github.io/p/landing.json).
Standard library only.  Run:  python .github/scripts/update_building.py [--selftest]
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
README, LANDING = ROOT / "README.md", ROOT / ".github" / "landing.json"
START, END = "<!-- BUILDING:START -->", "<!-- BUILDING:END -->"
RELEASES = re.compile(r"(<!-- RELEASES:START -->).*?(<!-- RELEASES:END -->)", re.S)
OWNER, LONGEST, SHOWN, MAX_AGE = "juw12", 130, 4, dt.timedelta(days=30)

BULLET = re.compile(r"^- \*\*\[(?P<name>[^\]]+)\]\((?P<url>[^)\s]+)\)\*\*(?P<rest>.*)$")
BADGE = re.compile(r"\[!\[[^\]]*\]\([^)]*\)\]\((?P<link>[^)\s]+)\)")
CODE = re.compile(r"(https://github\.com/[\w.-]+/[\w.-]+(?:/tree/[^)\s\"#]+)?)#readme")
TAIL = re.compile(r"\s*(?:<br>)?\s*<sub>.*?</sub>\s*$")
SUMMARY = re.compile(r"^(<summary><b>[^<]+</b>).*(</summary>)$")
FEATURED = re.compile(r"^### \[(?P<name>[^\]]+)\]\([^)]+\)\n(?P<body>.*?)(?=^#|\Z)", re.M | re.S)
VERSION = re.compile(r"^v?(\d+(?:\.\d+)*)$")


def visible(text: str) -> str:
    """The text a reader sees: link addresses and code ticks do not count."""
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text).replace("`", "")


def shorten(text: str) -> str:
    """Whole sentences up to LONGEST visible characters; one longer sentence is cut between two words."""
    text = " ".join(text.split())
    if len(visible(text)) <= LONGEST:
        return text
    kept = ""
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z\[`\"])", text):
        if len(visible(f"{kept} {sentence}".strip())) > LONGEST:
            break
        kept = f"{kept} {sentence}".strip()
    if kept:
        return kept
    words = visible(text)[: LONGEST - 1].rsplit(" ", 1)[0].rstrip(" ,;:(")
    return words + "…"


def tidy(line: str, landings: dict[str, str]) -> str:
    """One bullet in the standard form; a line that is not a project bullet comes back unchanged."""
    bullet = BULLET.match(line.rstrip())
    if not bullet:
        return line
    rest = bullet["rest"]
    code = CODE.search(rest)
    badge = next((match["link"] for match in BADGE.finditer(rest) if match["link"].startswith("https://github.com/")), "")
    source = code[1] if code else badge
    text = shorten(BADGE.sub("", TAIL.sub("", rest)).strip().lstrip(":").strip())
    about = landings.get(source.lower().rstrip("/"), "")
    links = [f"[about]({about})"] if about and about.rstrip("/") != bullet["url"].rstrip("/") else []
    links += [f"[code]({source}#readme)"] if source else []
    tail = f" <sub>{' · '.join(links)}</sub>" if links else ""
    return f"- **[{bullet['name']}]({bullet['url']})**: {text}{tail}"


def tidy_lists(readme: str, landings: dict[str, str]) -> str:
    if START not in readme or END not in readme:
        raise SystemExit(f"{START} and {END} are missing in README.md")
    head, rest = readme.split(START, 1)
    body, tail = rest.split(END, 1)
    lines = [tidy(line, landings) for line in body.split("\n")]
    for index, line in enumerate(lines):
        title = SUMMARY.match(line)
        if not title:
            continue
        names = []
        for later in lines[index + 1:]:
            if later.startswith("</details>"):
                break
            bullet = BULLET.match(later)
            if bullet:
                names.append(bullet["name"])
        lines[index] = f"{title[1]}<br><sub>{', '.join(names)}</sub>{title[2]}"
    return head + START + "\n".join(lines) + END + tail


def listed_repos(readme: str) -> dict[str, str]:
    """{owner/repo in lower case: the name the profile gives it}. Folders of a monorepo are left out."""
    blocks = [(item["name"], item["body"]) for item in FEATURED.finditer(readme)]
    blocks += [(bullet["name"], bullet["rest"]) for bullet in map(BULLET.match, readme.split("\n")) if bullet]
    found = {}
    for name, block in blocks:
        code = CODE.search(block)
        if code and "/tree/" not in code[1]:
            found.setdefault(code[1].removeprefix("https://github.com/").lower(), name)
    return found


def ask_github() -> list[dict]:
    query = (
        '{user(login:"%s"){repositories(first:100,ownerAffiliations:OWNER,privacy:PUBLIC,isFork:false,'
        "orderBy:{field:PUSHED_AT,direction:DESC}){nodes{nameWithOwner isArchived "
        "releases(first:8,orderBy:{field:CREATED_AT,direction:DESC}){nodes{tagName url publishedAt isDraft isPrerelease}}}}}}" % OWNER
    )
    request = urllib.request.Request(
        "https://api.github.com/graphql", data=json.dumps({"query": query}).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "juw12-profile"},
    )
    with urllib.request.urlopen(request, timeout=40) as response:
        return json.load(response)["data"]["user"]["repositories"]["nodes"]


def release_line(repos: list[dict], names: dict[str, str], now: dt.datetime) -> str:
    """The newest numbered release of each listed repo, newest first; empty when nothing came out lately."""
    newest = []
    for repo in repos:
        name = names.get(repo["nameWithOwner"].lower())
        numbered = [release for release in repo["releases"]["nodes"] if VERSION.match(release["tagName"]) and not release["isDraft"] and not release["isPrerelease"] and release["publishedAt"]]
        if name and numbered and not repo["isArchived"]:
            latest = max(numbered, key=lambda release: release["publishedAt"])
            newest.append((latest["publishedAt"], name, VERSION.match(latest["tagName"])[1], latest["url"]))
    parts = []
    for published, name, version, url in sorted(newest, reverse=True)[:SHOWN]:
        day = dt.datetime.fromisoformat(published.replace("Z", "+00:00"))
        if now - day <= MAX_AGE:
            parts.append(f"[{name} {version}]({url}) ({day.day} {day:%b})")
    return "Latest releases: " + " · ".join(parts) if parts else ""


def main() -> None:
    original = README.read_text(encoding="utf-8")
    manifest = json.loads(LANDING.read_text(encoding="utf-8")) if LANDING.exists() else {}
    landings = {source.lower().rstrip("/"): entry["landing"] for source, entry in manifest.items() if entry.get("landing")}
    updated = tidy_lists(original, landings)
    if RELEASES.search(updated) and os.environ.get("GITHUB_TOKEN"):
        try:
            line = release_line(ask_github(), listed_repos(updated), dt.datetime.now(dt.timezone.utc))
            updated = RELEASES.sub(lambda match: match[1] + line + match[2], updated)
        except (urllib.error.URLError, TimeoutError, KeyError, TypeError, ValueError) as error:
            print(f"Releases left as they are: {error}", file=sys.stderr)
    if updated != original:
        README.write_text(updated, encoding="utf-8", newline="\n")
    print("README.md updated" if updated != original else "No changes")


def selftest() -> None:
    landings = {"https://github.com/juw12/gate": "https://juw12.github.io/p/gate/"}
    old = (
        "- **[gate](https://juw12.github.io/gate/)** [![Source](https://img.shields.io/badge/source-x-24292f)](https://github.com/juw12/gate) "
        "[![new](https://img.shields.io/badge/new-WIP-0969da)](https://github.com/juw12/gate): A merge gate for code written by AI agents. "
        + "It batches and bisects tests, reverts a red main and holds risky changes for a named person. " * 2
        + "[Windows, Mac and Android apps](https://github.com/juw12/gate#get-it-on-your-device).<br><sub><!--live-->[README](https://github.com/juw12/gate#readme) · quiet this week<!--/live--></sub>"
    )
    new = "- **[gate](https://juw12.github.io/gate/)**: A merge gate for code written by AI agents. <sub>[about](https://juw12.github.io/p/gate/) · [code](https://github.com/juw12/gate#readme)</sub>"
    assert tidy(old, landings) == new, tidy(old, landings)
    assert tidy(new, landings) == new, "a tidy bullet must stay as it is"
    assert tidy("- a plain list item", landings) == "- a plain list item"
    assert len(visible(shorten("word " * 80))) <= LONGEST
    assert shorten("Uses [a very long link](https://example.com/" + "x" * 300 + ") only.").startswith("Uses [a very"), "an address does not count as text"
    page = f"top\n{START}\n<details>\n<summary><b>Tools</b> (9)</summary>\n\n{old}\n- **[B](https://b.example)**: Second.\n\n</details>\n{END}\nend"
    done = tidy_lists(page, landings)
    assert "<summary><b>Tools</b><br><sub>gate, B</sub></summary>" in done and done.startswith("top\n") and done.endswith("\nend")
    assert tidy_lists(done, landings) == done, "running twice changes nothing"
    card = "### [Cairn](https://c.example)\n\nNotes.\n\n[Code](https://github.com/juw12/cairn#readme)\n\n## Software\n"
    names = listed_repos(card + "\n" + new)
    assert names == {"juw12/cairn": "Cairn", "juw12/gate": "gate"}, names
    release = lambda tag, day: {"tagName": tag, "url": f"https://r/{tag}", "publishedAt": day, "isDraft": False, "isPrerelease": False}
    repos = [
        {"nameWithOwner": "juw12/gate", "isArchived": False, "releases": {"nodes": [release("desktop", "2026-12-20T00:00:00Z"), release("v0.5.0", "2026-12-01T00:00:00Z")]}},
        {"nameWithOwner": "juw12/cairn", "isArchived": False, "releases": {"nodes": [release("v2", "2026-12-09T00:00:00Z")]}},
        {"nameWithOwner": "juw12/unknown", "isArchived": False, "releases": {"nodes": [release("v9", "2026-12-24T00:00:00Z")]}},
    ]
    christmas = dt.datetime(2026, 12, 25, tzinfo=dt.timezone.utc)
    assert release_line(repos, names, christmas) == "Latest releases: [Cairn 2](https://r/v2) (9 Dec) · [gate 0.5.0](https://r/v0.5.0) (1 Dec)"
    assert release_line(repos, names, christmas + dt.timedelta(days=60)) == "", "old releases leave the page"
    print("selftest passed")


if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else main()
