#!/usr/bin/env python3
"""
build_index.py  -  packages/ -> site/: what hone and the website download.

    python tools/build_index.py [<folder>]          (default: site/)

    site/index.json                 the manifest: format, when it was built, how many packages, and for every shard its
                                    file, its sha256 and its count. `hone index update` reads this first and fetches only
                                    the shards whose sha256 is not the one it applied last time.
    site/shards/<key>.json          the packages whose NAME starts with <key> (a-z; `0-9` for a digit; `other` for the
                                    rest), one object each with the package file's fields as they are, sorted by address.

Seconds at 100,000 packages. Nothing is fetched: the package files are the truth, and the pull request that added each
one checked it against GitHub. The workflow publish.yml runs this on every merge and publishes the folder to GitHub Pages.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import registry  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(words):
    out = os.path.abspath(words[0]) if words else os.path.join(ROOT, "site")
    try:
        manifest = registry.build_site(ROOT, out)
    except registry.Problem as wrong:
        print("build_index.py: %s" % wrong)
        return 1
    for key, shard in manifest["shards"].items():
        print("  %-6s %5d packages   %s" % (key, shard["packages"], shard["sha256"][:12]))
    print("%d packages in %d shards -> %s  (built %s)" % (manifest["packages"], len(manifest["shards"]),
                                                        os.path.relpath(out, ROOT), manifest["built"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
