# sharp-packages

The index of [Sharp](https://github.com/AndroDevcd/Sharp) packages: what `hone search` and the site's Packages page look
through. It is a phone book, not a store. A package's code stays in its own GitHub repository, and `hone install` fetches
it from there by its tag whether the package is listed here or not. Being listed makes it findable.

## Listing your package

Your package already has a `settings.json` at the root of its repository with `kind`, `package`, `version` and `sharp`
(`hone check` tests them). To be listed it also says what it is:

```json
{
  "kind": "package",
  "package": "github.com/you/yaml",
  "version": "1.2.0",
  "sharp": "0.7.0",
  "description": "YAML files read and written as Sharp values",
  "tags": ["yaml", "files", "text"],
  "license": "Apache-2.0"
}
```

| setting | |
|---|---|
| `description` | one sentence, at most 200 characters: what `hone search` shows. Required |
| `tags` | up to 10 words of `a-z`, `0-9` and `-`: what `hone search --tag` and the site's filters use. Optional |
| `license` | a short name like `Apache-2.0` or `MIT`. Optional |

Tag the version (`git tag v1.2.0 && git push origin v1.2.0`), then, in a fork of this repository:

```
python tools/package.py add github.com/you/yaml
git add packages/you/yaml.json
git commit -m "yaml 1.2.0"
```

and open a pull request. The file is written FROM your `settings.json` at the tag, never by hand, and the pull request's
check reads your repository again: the tag exists, `settings.json` is there, and the file says what it says. When a newer
version is tagged, `python tools/package.py refresh github.com/you/yaml` moves the entry; `remove` takes it out.

Nothing about how the code inside your repository is laid out is looked at.

## What is here

```
packages/<owner>/<package>.json      one file per listed package, by GitHub account (the source of truth)
tools/package.py                     add | refresh | remove | check
tools/build_index.py                 packages/ -> site/: the shards and the manifest
tools/tests/                         python -m unittest discover -s tools/tests
.github/workflows/check.yml          a pull request: the touched files checked against GitHub
.github/workflows/publish.yml        a merge: the site built and published to GitHub Pages
```

Published at `https://androdevcd.github.io/sharp-packages/`: `index.json` (the manifest: every shard with its SHA-256) and
`shards/<letter>.json` (the packages whose name starts with that letter). `hone index update` downloads the manifest and
only the shards whose hash changed; `hone search` then runs on the copy on your machine. The design, and why it holds at
100,000 packages: `doc/ideas/package_index.md` in the Sharp repository.
