#!/usr/bin/env python3
"""
package.py  -  one package in the index: add it, refresh it, remove it, check it.

    python tools/package.py add github.com/<owner>/<repo> [version]   write packages/<owner>/<repo>.json from the package's
                                                                      settings.json at its newest tag (or at v<version>)
    python tools/package.py refresh [github.com/<owner>/<repo>]       the same again for one package, or for every listed one:
                                                                      a newer tag moves `version`, a changed description follows
    python tools/package.py remove github.com/<owner>/<repo>          take its file out
    python tools/package.py check <file> ...                          what a pull request runs on the files it touched: the
                                                                      shape, the place, and GitHub's truth (tag, settings.json)

The stopgap for people until hone opens the pull request itself: fork, run `add`, commit the file, open a pull request.
Nothing is written by hand: the package's own settings.json is the truth (doc/ideas/package_index.md in the Sharp repository).
Exit code 1 when something stands in the way; it says what.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import registry  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def say(line):
    print(line, flush=True)


def add(github, written, version=None):
    owner, repo = registry.parse_address(written)
    listing = registry.fetch_listing(github, owner, repo, version)
    path = registry.package_path(ROOT, owner, repo)
    was = os.path.isfile(path)
    registry.write_json(path, listing)
    say("%s v%s: settings.json ok (sharp %s%s)" % (listing["package"], listing["version"], listing["sharp"],
                                                   ", %d stars" % listing["stars"] if "stars" in listing else ""))
    say("%s %s" % ("updated" if was else "wrote", os.path.relpath(path, ROOT)))
    return listing


def refresh(github, written=None):
    """every listed package (or one) looked up again; says which ones moved"""
    if written is not None:
        owner, repo = registry.parse_address(written)
        if not os.path.isfile(registry.package_path(ROOT, owner, repo)):
            raise registry.Problem("%s is not listed: package.py add lists it" % registry.address_text(owner, repo))
        chosen = [(registry.package_path(ROOT, owner, repo), registry.read_json(registry.package_path(ROOT, owner, repo)))]
    else:
        chosen = registry.load_packages(ROOT)
    moved, failed = 0, 0
    for path, listing in chosen:
        owner, repo = registry.parse_address(listing["package"])
        try:
            fresh = registry.fetch_listing(github, owner, repo)
        except registry.Problem as wrong:
            failed += 1
            say("%s: %s" % (listing["package"], wrong))
            continue
        before = dict(listing)
        before.pop("updated", None)
        after = dict(fresh)
        after.pop("updated", None)
        if before != after:
            registry.write_json(path, fresh)
            moved += 1
            say("%s: %s -> %s" % (fresh["package"], listing.get("version"), fresh["version"]) if listing.get("version") != fresh["version"]
                else "%s: the description, tags or license changed" % fresh["package"])
    say("%d packages looked up, %d changed, %d could not be" % (len(chosen), moved, failed))
    if failed:
        raise registry.Problem("%d packages could not be refreshed (above)" % failed)


def remove(written):
    owner, repo = registry.parse_address(written)
    path = registry.package_path(ROOT, owner, repo)
    if not os.path.isfile(path):
        raise registry.Problem("%s is not listed" % registry.address_text(owner, repo))
    os.remove(path)
    folder = os.path.dirname(path)
    if not os.listdir(folder):
        os.rmdir(folder)
    say("removed %s" % os.path.relpath(path, ROOT))


def check(github, files):
    """every file: its problems, or `ok`; Problem when any has one"""
    wrong = 0
    for file in files:
        path = os.path.abspath(file)
        if not os.path.isfile(path):
            say("%s: removed (nothing to check)" % file)
            continue
        try:
            listing = registry.read_json(path)
        except ValueError as broken:
            say("%s: not JSON: %s" % (file, broken))
            wrong += 1
            continue
        problems = registry.check_listing(github, path, listing, ROOT)
        if problems:
            wrong += 1
            say("%s:" % file)
            for problem in problems:
                say("  - " + problem)
        else:
            say("%s: ok (%s v%s)" % (file, listing["package"], listing["version"]))
    if wrong:
        raise registry.Problem("%d of %d files have problems" % (wrong, len(files)))


def main(words):
    if not words or words[0] in ("help", "-h", "--help"):
        say(__doc__.strip())
        return 0
    github = registry.GitHub()
    command, rest = words[0], words[1:]
    try:
        if command == "add":
            if len(rest) not in (1, 2):
                raise registry.Problem("add takes an address and an optional version: package.py add github.com/<owner>/<repo> [1.2.0]")
            add(github, rest[0], rest[1] if len(rest) == 2 else None)
        elif command == "refresh":
            if len(rest) > 1:
                raise registry.Problem("refresh takes one address, or none for every listed package")
            refresh(github, rest[0] if rest else None)
        elif command == "remove":
            if len(rest) != 1:
                raise registry.Problem("remove takes an address: package.py remove github.com/<owner>/<repo>")
            remove(rest[0])
        elif command == "check":
            if not rest:
                raise registry.Problem("check takes the files to check: package.py check packages/<owner>/<repo>.json ...")
            check(github, rest)
        else:
            raise registry.Problem("there is no command `%s`: add, refresh, remove, check" % command)
    except registry.Problem as wrong:
        say("package.py: %s" % wrong)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
