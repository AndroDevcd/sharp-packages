#!/usr/bin/env python3
"""
registry.py  -  what package.py and build_index.py share: the shape of a package file, the checks, the shards, GitHub.

THE INDEX IS A PHONE BOOK, NOT A STORE (doc/ideas/package_index.md in the Sharp repository). A package's code stays in its
own GitHub repository; `hone install` fetches it from there by its tag. This repository only lists what exists:

    packages/<owner>/<package>.json      one file per package, written by `package.py add` FROM THE PACKAGE'S OWN settings.json
    site/index.json                      the manifest: every shard with its sha256 (what `hone index update` reads first)
    site/shards/<key>.json               the packages whose NAME starts with <key>: a-z, 0-9, other

Only the standard library is used (urllib, json, hashlib): the scripts run on any Python 3.8+, on the GitHub runner and on
a laptop alike. Nothing here needs a GitHub token; with GITHUB_TOKEN set, the stars are looked up too.
"""
import datetime
import hashlib
import json
import os
import re
import urllib.error
import urllib.request

FORMAT = 1
DESCRIPTION_MOST = 200
TAGS_MOST = 10
TAG_WORD = re.compile(r"^[a-z0-9-]{1,30}$")
# a GitHub account: letters, digits, single hyphens inside, at most 39; a repository: letters, digits, . - _
OWNER = re.compile(r"^[a-z0-9](?:-?[a-z0-9]){0,38}$")
REPO = re.compile(r"^[a-z0-9._-]{1,100}$")
VERSION = re.compile(r"^\d+\.\d+\.\d+$")


class Problem(Exception):
    """something a person has to fix; its message says what"""


# ------------------------------------------------------------------------------------------ addresses and shards

def parse_address(text):
    """`github.com/Owner/Repo` or `Owner/Repo` -> ("owner", "repo"), lower case as everywhere in hone"""
    written = (text or "").strip().lower()
    if written.startswith("https://"):
        written = written[len("https://"):]
    if written.startswith("github.com/"):
        written = written[len("github.com/"):]
    if written.endswith(".git"):
        written = written[:-4]
    parts = written.strip("/").split("/")
    if len(parts) != 2 or not OWNER.match(parts[0]) or not REPO.match(parts[1]):
        raise Problem("`%s` is not a package address: write it as github.com/<owner>/<repo>" % text)
    return parts[0], parts[1]


def address_text(owner, repo):
    return "github.com/%s/%s" % (owner, repo)


def shard_of(name):
    """the shard a package NAME goes to: its first letter, `0-9` for a digit, `other` for anything else (`.github`, `-x`)"""
    first = name[:1].lower()
    if "a" <= first <= "z":
        return first
    if "0" <= first <= "9":
        return "0-9"
    return "other"


def package_path(root, owner, repo):
    return os.path.join(root, "packages", owner, repo + ".json")


def version_key(version):
    return tuple(int(n) for n in version.split("."))


def newest_version(tags):
    """the highest `vX.Y.Z` among git tags (other tags are not versions); None when there is none"""
    versions = [tag[1:] for tag in tags if tag.startswith("v") and VERSION.match(tag[1:])]
    if not versions:
        return None
    return max(versions, key=version_key)


# ------------------------------------------------------------------------------------------ files

def read_json(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


def load_packages(root):
    """every package file under packages/, as (path, data), sorted by path"""
    found = []
    top = os.path.join(root, "packages")
    if not os.path.isdir(top):
        return found
    for owner in sorted(os.listdir(top)):
        folder = os.path.join(top, owner)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if name.endswith(".json"):
                path = os.path.join(folder, name)
                found.append((path, read_json(path)))
    return found


# ------------------------------------------------------------------------------------------ the checks

def settings_problems(owner, repo, version, settings):
    """
    What is wrong with a package's settings.json for being listed at `version`: THE LOOSE VALIDATION. Only the file at the
    root of the repository is looked at; how the code is laid out is the author's business. Empty when it is fine.
    """
    address = address_text(owner, repo)
    found = []
    if not isinstance(settings, dict):
        return ["settings.json must hold one JSON object"]
    if settings.get("kind") != "package":
        found.append('settings.json must say "kind": "package"')
    said = str(settings.get("package", ""))
    if said.lower() != address:
        found.append('settings.json says "package": "%s" but the package is %s' % (said, address))
    if str(settings.get("version", "")) != version:
        found.append('settings.json says "version": "%s" but the tag is v%s' % (settings.get("version", ""), version))
    sharp = settings.get("sharp")
    if not isinstance(sharp, str) or not VERSION.match(sharp):
        found.append('settings.json needs "sharp": the lowest Sharp version the package runs on, like "0.7.0"')
    description = settings.get("description")
    if not isinstance(description, str) or not description.strip():
        found.append('settings.json needs "description": one sentence about the package (what hone search shows)')
    elif len(description.strip()) > DESCRIPTION_MOST:
        found.append('"description" is %d characters; at most %d' % (len(description.strip()), DESCRIPTION_MOST))
    elif "\n" in description.strip():
        found.append('"description" is one line')
    tags = settings.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        found.append('"tags" is a list of words: ["yaml", "files"]')
    else:
        if len(tags) > TAGS_MOST:
            found.append('"tags" has %d words; at most %d' % (len(tags), TAGS_MOST))
        for tag in tags:
            if not TAG_WORD.match(tag):
                found.append('the tag "%s" is not a word of a-z, 0-9 and -, at most 30 characters' % tag)
        if len(set(tags)) != len(tags):
            found.append('"tags" names a word twice')
    license_name = settings.get("license")
    if license_name is not None and (not isinstance(license_name, str) or not license_name.strip() or len(license_name) > 60):
        found.append('"license" is a short name like "Apache-2.0" or "MIT"')
    return found


def listing_of(owner, repo, version, settings, updated=None, stars=None):
    """the package file's content, made from a settings.json that passed settings_problems"""
    made = {
        "package": address_text(owner, repo),
        "description": settings["description"].strip(),
        "tags": list(settings.get("tags", [])),
    }
    if settings.get("license"):
        made["license"] = settings["license"].strip()
    made["version"] = version
    made["sharp"] = settings["sharp"]
    if stars is not None:
        made["stars"] = int(stars)
    made["updated"] = updated or datetime.date.today().isoformat()
    return made


def listing_problems(path, listing, root):
    """what is wrong with a package file by itself: its shape and its place. `root` is the repository's folder"""
    found = []
    if not isinstance(listing, dict):
        return ["the file must hold one JSON object"]
    try:
        owner, repo = parse_address(str(listing.get("package", "")))
    except Problem as wrong:
        return [str(wrong)]
    wanted = os.path.normcase(os.path.abspath(package_path(root, owner, repo)))
    if os.path.normcase(os.path.abspath(path)) != wanted:
        found.append("the file of %s is packages/%s/%s.json" % (address_text(owner, repo), owner, repo))
    version = str(listing.get("version", ""))
    if not VERSION.match(version):
        found.append('"version" must be like 1.2.0')
    for key in ("description", "sharp", "updated"):
        if not isinstance(listing.get(key), str) or not listing[key]:
            found.append('"%s" is missing' % key)
    if not isinstance(listing.get("tags"), list):
        found.append('"tags" is missing (an empty list is fine)')
    return found


def listing_matches(listing, settings):
    """the fields the index copies from settings.json must be those of settings.json at the listed version"""
    found = []
    if listing.get("description") != settings.get("description", "").strip():
        found.append('"description" differs from the one in settings.json at v%s: run package.py refresh' % listing.get("version"))
    if list(listing.get("tags", [])) != list(settings.get("tags", [])):
        found.append('"tags" differ from those in settings.json at v%s: run package.py refresh' % listing.get("version"))
    if (listing.get("license") or None) != ((settings.get("license") or "").strip() or None):
        found.append('"license" differs from the one in settings.json at v%s: run package.py refresh' % listing.get("version"))
    if listing.get("sharp") != settings.get("sharp"):
        found.append('"sharp" differs from the one in settings.json at v%s: run package.py refresh' % listing.get("version"))
    return found


# ------------------------------------------------------------------------------------------ GitHub

class GitHub:
    """
    GitHub, public repositories. The tag list is git's own refs endpoint and settings.json a plain raw download: neither
    counts against the REST API's 60 anonymous requests an hour. The API is asked only for the stars and a tag's date, and
    only as far as it allows (a refusal leaves those out). A test replaces this class with a stub.
    """

    def __init__(self, token=None, agent="sharp-packages"):
        self.token = token or os.environ.get("GITHUB_TOKEN")
        self.agent = agent

    def _get(self, url, api=False):
        request = urllib.request.Request(url, headers={"User-Agent": self.agent})
        if api:
            request.add_header("Accept", "application/vnd.github+json")
            if self.token:
                request.add_header("Authorization", "Bearer " + self.token)
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.read().decode("utf-8", errors="replace")

    def tags(self, owner, repo):
        """the repository's tags; Problem when it is not there or not public"""
        url = "https://github.com/%s/%s.git/info/refs?service=git-upload-pack" % (owner, repo)
        try:
            text = self._get(url)
        except urllib.error.HTTPError as refused:
            if refused.code in (401, 404):
                raise Problem("%s is not on GitHub, or is not public" % address_text(owner, repo))
            raise Problem("github.com answered %s for the tags of %s" % (refused.code, address_text(owner, repo)))
        except urllib.error.URLError as failed:
            raise Problem("could not reach github.com: %s" % failed.reason)
        return tags_of_refs(text)

    def settings_at(self, owner, repo, tag):
        """settings.json at the root of the repository at `tag`; None when there is none"""
        url = "https://raw.githubusercontent.com/%s/%s/%s/settings.json" % (owner, repo, tag)
        try:
            text = self._get(url)
        except urllib.error.HTTPError as refused:
            if refused.code == 404:
                return None
            raise Problem("github answered %s for settings.json of %s at %s" % (refused.code, address_text(owner, repo), tag))
        except urllib.error.URLError as failed:
            raise Problem("could not reach github: %s" % failed.reason)
        try:
            return json.loads(text)
        except ValueError as broken:
            raise Problem("settings.json of %s at %s is not JSON: %s" % (address_text(owner, repo), tag, broken))

    def tag_date(self, owner, repo, tag):
        """the date (YYYY-MM-DD) of the commit the tag points at; None when the API will not say"""
        try:
            text = self._get("https://api.github.com/repos/%s/%s/commits/%s" % (owner, repo, tag), api=True)
            return json.loads(text)["commit"]["committer"]["date"][:10]
        except (urllib.error.URLError, ValueError, KeyError, TypeError):
            return None

    def stars(self, owner, repo):
        """the repository's stars; None when the API will not say"""
        try:
            text = self._get("https://api.github.com/repos/%s/%s" % (owner, repo), api=True)
            return int(json.loads(text)["stargazers_count"])
        except (urllib.error.URLError, ValueError, KeyError, TypeError):
            return None


def tags_of_refs(text):
    """
    the tags in what git's HTTP endpoint answers: pkt-lines, each a 4-digit hex length (itself counted) and that many
    bytes; `0000` is a break; a line is `<object> <ref>`, the first with capabilities after a 0 byte. `refs/tags/x^{}` is
    the commit an annotated tag points at: skipped.
    """
    found = []
    at = 0
    while at + 4 <= len(text):
        try:
            length = int(text[at:at + 4], 16)
        except ValueError:
            raise Problem("github.com sent a list of tags that cannot be read")
        if length == 0:
            at += 4
            continue
        if length < 4:
            raise Problem("github.com sent a list of tags that cannot be read")
        line = text[at + 4:at + length]
        at += length
        line = line.split("\0", 1)[0].rstrip("\n")
        if " " not in line:
            continue
        ref = line.split(" ", 1)[1]
        if ref.startswith("refs/tags/") and not ref.endswith("^{}"):
            found.append(ref[len("refs/tags/"):])
    return found


# ------------------------------------------------------------------------------------------ one package, with GitHub

def fetch_listing(github, owner, repo, version=None):
    """
    The package file's content for a package on GitHub: its newest tag (or `version`), its settings.json there, checked.
    Problem says what stands in the way.
    """
    tags = github.tags(owner, repo)
    if version is None:
        version = newest_version(tags)
        if version is None:
            raise Problem("%s has no tag like v1.0.0: a version is a tag" % address_text(owner, repo))
    elif "v" + version not in tags:
        raise Problem("%s has no tag v%s" % (address_text(owner, repo), version))
    settings = github.settings_at(owner, repo, "v" + version)
    if settings is None:
        raise Problem("%s has no settings.json at the root of the repository at v%s" % (address_text(owner, repo), version))
    problems = settings_problems(owner, repo, version, settings)
    if problems:
        raise Problem("%s v%s cannot be listed:\n  - %s" % (address_text(owner, repo), version, "\n  - ".join(problems)))
    updated = github.tag_date(owner, repo, "v" + version)
    stars = github.stars(owner, repo) if github.token else None
    return listing_of(owner, repo, version, settings, updated, stars)


def check_listing(github, path, listing, root):
    """every problem of a package file: its shape, its place, and GitHub's truth about it"""
    found = listing_problems(path, listing, root)
    if found:
        return found
    owner, repo = parse_address(listing["package"])
    version = listing["version"]
    try:
        tags = github.tags(owner, repo)
        if "v" + version not in tags:
            return ["%s has no tag v%s" % (address_text(owner, repo), version)]
        settings = github.settings_at(owner, repo, "v" + version)
    except Problem as wrong:
        return [str(wrong)]
    if settings is None:
        return ["%s has no settings.json at v%s" % (address_text(owner, repo), version)]
    found = settings_problems(owner, repo, version, settings)
    if found:
        return found
    return listing_matches(listing, settings)


# ------------------------------------------------------------------------------------------ the site

def sha256_of(data):
    return hashlib.sha256(data).hexdigest()


def build_site(root, out, now=None):
    """
    packages/ -> `out`: shards/<key>.json (the listings whose name starts with <key>, sorted by address) and index.json
    (the manifest: format, built, every shard's file, sha256 and count). Returns the manifest. Files of `out` that no
    shard needs any more are removed, so a letter that lost its last package loses its shard.
    """
    shards = {}
    for path, listing in load_packages(root):
        problems = listing_problems(path, listing, root)
        if problems:
            raise Problem("%s: %s" % (os.path.relpath(path, root), "; ".join(problems)))
        shards.setdefault(shard_of(listing["package"].split("/")[-1]), []).append(listing)
    shard_folder = os.path.join(out, "shards")
    os.makedirs(shard_folder, exist_ok=True)
    manifest = {"format": FORMAT, "built": (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "packages": sum(len(rows) for rows in shards.values()), "shards": {}}
    for key in sorted(shards):
        rows = sorted(shards[key], key=lambda row: row["package"])
        data = (json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        with open(os.path.join(shard_folder, key + ".json"), "wb") as file:
            file.write(data)
        manifest["shards"][key] = {"file": "shards/%s.json" % key, "sha256": sha256_of(data), "packages": len(rows)}
    for name in os.listdir(shard_folder):
        if name.endswith(".json") and name[:-5] not in shards:
            os.remove(os.path.join(shard_folder, name))
    write_json(os.path.join(out, "index.json"), manifest)
    with open(os.path.join(out, ".nojekyll"), "w") as file:     # GitHub Pages: serve the files as they are
        file.write("")
    return manifest
