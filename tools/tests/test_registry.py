"""
The tools, without GitHub: a stub plays GitHub (tags and a settings.json per tag).

    python -m unittest discover -s tools/tests
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import registry  # noqa: E402


class FakeGitHub:
    """repositories as {"owner/repo": {"v1.0.0": settings_dict_or_None, ...}}; a missing repository is not public"""

    def __init__(self, repos, token=None):
        self.repos = repos
        self.token = token
        self.asked = []

    def tags(self, owner, repo):
        self.asked.append("tags %s/%s" % (owner, repo))
        if "%s/%s" % (owner, repo) not in self.repos:
            raise registry.Problem("github.com/%s/%s is not on GitHub, or is not public" % (owner, repo))
        return list(self.repos["%s/%s" % (owner, repo)].keys())

    def settings_at(self, owner, repo, tag):
        return self.repos["%s/%s" % (owner, repo)].get(tag)

    def tag_date(self, owner, repo, tag):
        return "2026-12-10"

    def stars(self, owner, repo):
        return 7


def settings(address="github.com/ana/yaml", version="1.2.0", **more):
    made = {"kind": "package", "package": address, "version": version, "sharp": "0.7.0",
            "description": "YAML files read and written as Sharp values", "tags": ["yaml", "files"]}
    made.update(more)
    return made


class Shards(unittest.TestCase):
    def test_first_letter_of_the_package_name(self):
        self.assertEqual(registry.shard_of("yaml"), "y")
        self.assertEqual(registry.shard_of("Yaml"), "y")
        self.assertEqual(registry.shard_of("3d-things"), "0-9")
        self.assertEqual(registry.shard_of(".github"), "other")
        self.assertEqual(registry.shard_of("_private"), "other")
        self.assertEqual(registry.shard_of("-odd"), "other")

    def test_addresses(self):
        self.assertEqual(registry.parse_address("github.com/Ana/Yaml"), ("ana", "yaml"))
        self.assertEqual(registry.parse_address("ana/yaml"), ("ana", "yaml"))
        self.assertEqual(registry.parse_address("https://github.com/ana/yaml.git"), ("ana", "yaml"))
        for bad in ("yaml", "gitlab.com/ana/yaml", "ana/yaml/extra", "-ana/yaml", ""):
            with self.assertRaises(registry.Problem):
                registry.parse_address(bad)

    def test_newest_version_ignores_tags_that_are_not_versions(self):
        self.assertEqual(registry.newest_version(["v1.2.0", "v1.10.0", "v1.9.0", "latest", "v2"]), "1.10.0")
        self.assertIsNone(registry.newest_version(["latest"]))

    def test_tags_of_git_refs(self):
        def pkt(text):
            return "%04x%s" % (len(text) + 4, text)
        body = ("001e# service=git-upload-pack\n0000"
                + pkt("1111111111111111111111111111111111111111 HEAD\0multi_ack\n")
                + pkt("2222222222222222222222222222222222222222 refs/tags/v1.0.0\n")
                + pkt("3333333333333333333333333333333333333333 refs/tags/v1.1.0\n")
                + pkt("4444444444444444444444444444444444444444 refs/tags/v1.1.0^{}\n")
                + "0000")
        self.assertEqual(registry.tags_of_refs(body), ["v1.0.0", "v1.1.0"])


class SettingsChecks(unittest.TestCase):
    def problems(self, **more):
        return registry.settings_problems("ana", "yaml", "1.2.0", settings(**more))

    def test_a_good_one_has_none(self):
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.problems(license="MIT", tags=[]), [])
        self.assertEqual(registry.settings_problems("ana", "yaml", "1.2.0", settings(address="github.com/Ana/YAML")), [])

    def test_each_rule(self):
        self.assertIn('"kind": "package"', self.problems(kind="program")[0])
        self.assertIn("but the package is", self.problems(address="github.com/ana/other")[0])
        self.assertIn("but the tag is v1.2.0", self.problems(version="1.2.1")[0])
        self.assertIn('"sharp"', self.problems(sharp=None)[0])
        self.assertIn('"description"', self.problems(description="")[0])
        self.assertIn("at most 200", self.problems(description="x" * 201)[0])
        self.assertIn("one line", self.problems(description="two\nlines")[0])
        self.assertIn("list of words", self.problems(tags="yaml")[0])
        self.assertIn("at most 10", self.problems(tags=[str(n) for n in range(11)])[0])
        self.assertIn("not a word", self.problems(tags=["Yaml Files"])[0])
        self.assertIn("twice", self.problems(tags=["a", "a"])[0])
        self.assertIn('"license"', self.problems(license="")[0])

    def test_the_listing_made_from_settings(self):
        made = registry.listing_of("ana", "yaml", "1.2.0", settings(license=" MIT "), "2026-12-10", 7)
        self.assertEqual(made, {"package": "github.com/ana/yaml", "description": "YAML files read and written as Sharp values",
                                "tags": ["yaml", "files"], "license": "MIT", "version": "1.2.0", "sharp": "0.7.0",
                                "stars": 7, "updated": "2026-12-10"})
        without = registry.listing_of("ana", "yaml", "1.2.0", settings())
        self.assertNotIn("stars", without)
        self.assertNotIn("license", without)


class WithARepository(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp("sharp-packages")
        os.makedirs(os.path.join(self.root, "packages"))

    def tearDown(self):
        shutil.rmtree(self.root)

    def path(self, owner, repo):
        return registry.package_path(self.root, owner, repo)

    def test_fetch_takes_the_newest_tag_and_checks_its_settings(self):
        github = FakeGitHub({"ana/yaml": {"v1.0.0": settings(version="1.0.0"), "v1.2.0": settings(), "latest": None}}, token="t")
        made = registry.fetch_listing(github, "ana", "yaml")
        self.assertEqual(made["version"], "1.2.0")
        self.assertEqual(made["stars"], 7)
        self.assertEqual(made["updated"], "2026-12-10")
        self.assertEqual(registry.fetch_listing(github, "ana", "yaml", "1.0.0")["version"], "1.0.0")
        with self.assertRaises(registry.Problem) as refused:
            registry.fetch_listing(github, "ana", "yaml", "9.9.9")
        self.assertIn("no tag v9.9.9", str(refused.exception))

    def test_fetch_refuses_what_cannot_be_listed(self):
        github = FakeGitHub({"ana/none": {"latest": None}, "ana/bare": {"v1.0.0": None},
                             "ana/mute": {"v1.0.0": settings(address="github.com/ana/mute", version="1.0.0", description="")}})
        for repo, words in (("gone", "not on GitHub"), ("none", "no tag like v1.0.0"), ("bare", "no settings.json"), ("mute", '"description"')):
            with self.assertRaises(registry.Problem) as refused:
                registry.fetch_listing(github, "ana", repo)
            self.assertIn(words, str(refused.exception), repo)

    def test_check_a_file_against_github(self):
        github = FakeGitHub({"ana/yaml": {"v1.2.0": settings()}})
        listing = registry.fetch_listing(github, "ana", "yaml")
        path = self.path("ana", "yaml")
        registry.write_json(path, listing)
        self.assertEqual(registry.check_listing(github, path, listing, self.root), [])
        # the wrong place
        elsewhere = self.path("ana", "other")
        self.assertIn("packages/ana/yaml.json", registry.check_listing(github, elsewhere, listing, self.root)[0])
        # a description that is not the repository's
        changed = dict(listing, description="something else")
        self.assertIn('"description" differs', registry.check_listing(github, path, changed, self.root)[0])
        # a version the repository has no tag for
        self.assertIn("no tag v2.0.0", registry.check_listing(github, path, dict(listing, version="2.0.0"), self.root)[0])
        # a file with no shape
        self.assertIn('"version"', registry.check_listing(github, path, {"package": "github.com/ana/yaml"}, self.root)[0])

    def test_build_makes_shards_and_a_manifest_with_hashes(self):
        github = FakeGitHub({"ana/yaml": {"v1.2.0": settings()},
                             "bob/yet-another": {"v0.1.0": settings("github.com/bob/yet-another", "0.1.0", tags=[])},
                             "bob/3d": {"v2.0.0": settings("github.com/bob/3d", "2.0.0")},
                             "cy/.dotted": {"v1.0.0": settings("github.com/cy/.dotted", "1.0.0")}})
        for owner, repo in (("ana", "yaml"), ("bob", "yet-another"), ("bob", "3d"), ("cy", ".dotted")):
            registry.write_json(self.path(owner, repo), registry.fetch_listing(github, owner, repo))
        out = os.path.join(self.root, "site")
        manifest = registry.build_site(self.root, out)
        self.assertEqual(manifest["format"], 1)
        self.assertEqual(manifest["packages"], 4)
        self.assertEqual(sorted(manifest["shards"]), ["0-9", "other", "y"])
        self.assertEqual(manifest["shards"]["y"]["packages"], 2)
        with open(os.path.join(out, "shards", "y.json"), "rb") as file:
            data = file.read()
        self.assertEqual(registry.sha256_of(data), manifest["shards"]["y"]["sha256"])
        rows = json.loads(data)
        self.assertEqual([row["package"] for row in rows], ["github.com/ana/yaml", "github.com/bob/yet-another"])
        self.assertEqual(rows[0]["description"], "YAML files read and written as Sharp values")
        self.assertTrue(os.path.isfile(os.path.join(out, ".nojekyll")))
        # a package gone: its shard goes too, the manifest with it
        os.remove(self.path("bob", "3d"))
        again = registry.build_site(self.root, out)
        self.assertEqual(sorted(again["shards"]), ["other", "y"])
        self.assertFalse(os.path.exists(os.path.join(out, "shards", "0-9.json")))

    def test_build_refuses_a_file_in_the_wrong_place(self):
        registry.write_json(self.path("ana", "wrong"), registry.listing_of("ana", "yaml", "1.2.0", settings()))
        with self.assertRaises(registry.Problem) as refused:
            registry.build_site(self.root, os.path.join(self.root, "site"))
        self.assertIn("packages/ana/yaml.json", str(refused.exception))


if __name__ == "__main__":
    unittest.main()
