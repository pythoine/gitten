from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from shutil import which

from gitten.git_backend import GitRepository, Remote
from gitten.remote_web import remote_web_url, select_remote_web_url


class RemoteWebTests(unittest.TestCase):
    def test_http_and_https_urls_preserve_host_path_but_not_credentials(self):
        examples = {
            "https://github.com/owner/repo.git": "https://github.com/owner/repo",
            "https://user:secret@github.com/owner/repo.git/?token=secret#private": "https://github.com/owner/repo",
            "http://git.example.org:8080/group/subgroup/repo.git": "http://git.example.org:8080/group/subgroup/repo",
            "https://[::1]:8443/group/repo.git": "https://[::1]:8443/group/repo",
            "https://github.com/owner/repo": "https://github.com/owner/repo",
            "https://gitlab.com/group/subgroup/repo.git": "https://gitlab.com/group/subgroup/repo",
        }
        for raw, expected in examples.items():
            with self.subTest(raw=raw):
                self.assertEqual(remote_web_url(raw), expected)

    def test_public_host_ssh_and_git_urls(self):
        examples = {
            "git@github.com:owner/repo.git": "https://github.com/owner/repo",
            "ssh://git@github.com:22/owner/repo.git": "https://github.com/owner/repo",
            "ssh://git@gitlab.com/group/sub/repo.git": "https://gitlab.com/group/sub/repo",
            "git@bitbucket.org:workspace/repo.git": "https://bitbucket.org/workspace/repo",
            "git@codeberg.org:owner/repo.git": "https://codeberg.org/owner/repo",
            "git://github.com:9418/owner/repo.git": "https://github.com/owner/repo",
        }
        for raw, expected in examples.items():
            with self.subTest(raw=raw):
                self.assertEqual(remote_web_url(raw), expected)

    def test_local_unsupported_ambiguous_or_malformed_locations_are_not_openable(self):
        for raw in ("", "/tmp/local.git", "../local.git", "~/local.git", "C:/local.git",
                    r"C:\local.git", "file:///tmp/local.git", "ext::some-command",
                    "ssh://git@internal.example/owner/repo.git", "git@unmapped.example:owner/repo.git",
                    "ssh://git@github.com:1234/owner/repo.git",
                    "https://github.com", "https://github.com/owner", "https://[bad/repo.git",
                    "https://example.org:bad/group/repo.git",
                    "https://example.org/group/../repo.git",
                    "https://example.org/group/%2e%2e/repo.git",
                    "https://example.org/group/%2fother.git",
                    "https://example.org/group/%0Arepo.git",
                    "git@github.com:owner/repo.git?token=secret",
                    "git@github.com:owner/repo.git#secret",
                    "https://evil.example\\@github.com/owner/repo.git"):
            with self.subTest(raw=raw):
                self.assertIsNone(remote_web_url(raw))

    def test_origin_then_single_distinct_valid_remote(self):
        origin = Remote("origin", "git@github.com:me/fork.git", "https://github.com/me/push.git")
        upstream = Remote("upstream", "https://github.com/project/repo.git", "")
        backup = Remote("backup", "git@github.com:project/repo.git", "")
        local = Remote("local", "/tmp/repo.git", "")
        fallback = Remote("origin", "/tmp/repo.git", "git@github.com:me/publish.git")
        self.assertEqual(select_remote_web_url([upstream, origin]), "https://github.com/me/fork")
        self.assertEqual(select_remote_web_url([upstream, local]), "https://github.com/project/repo")
        self.assertEqual(select_remote_web_url([upstream, backup]), "https://github.com/project/repo")
        self.assertEqual(select_remote_web_url([upstream, fallback]), "https://github.com/me/publish")
        self.assertIsNone(select_remote_web_url([upstream, Remote("other", "https://github.com/a/b.git", "")]))
        self.assertIsNone(select_remote_web_url([local]))
        self.assertIsNone(select_remote_web_url([]))

    @unittest.skipUnless(which("git"), "Git executable required")
    def test_real_git_remote_configuration_lifecycle_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = GitRepository.init(Path(tmp) / "example")
            self.assertIsNone(select_remote_web_url(repo.remotes()))
            repo.add_remote("origin", "git@github.com:owner/first.git")
            self.assertEqual(select_remote_web_url(repo.remotes()), "https://github.com/owner/first")
            repo.set_remote_url("origin", "https://github.com/owner/second.git")
            self.assertEqual(select_remote_web_url(repo.remotes()), "https://github.com/owner/second")
            repo.remove_remote("origin")
            self.assertIsNone(select_remote_web_url(repo.remotes()))
