from __future__ import annotations
import unittest
from unittest.mock import patch

from gitten.github_auth import (
    github_login_args,
    github_logout_args,
    github_setup_git_args,
    github_status_args,
    is_remote_authentication_error,
    parse_github_status,
    remote_auth_target,
    sanitize_auth_output,
)


class GitHubAuthTests(unittest.TestCase):
    def test_remote_auth_target_https_github(self) -> None:
        target = remote_auth_target("https://github.com/pythoine/gitten.git")
        self.assertIsNotNone(target)
        self.assertEqual(target.host, "github.com")
        self.assertEqual(target.protocol, "https")
        self.assertEqual(target.provider, "GitHub")
        self.assertTrue(target.supports_gui_auth)

    def test_remote_auth_target_ssh_github(self) -> None:
        target = remote_auth_target("git@github.com:pythoine/gitten.git")
        self.assertIsNotNone(target)
        self.assertEqual(target.host, "github.com")
        self.assertEqual(target.protocol, "ssh")
        self.assertFalse(target.supports_gui_auth)

    def test_local_paths_are_not_remote_auth_targets(self) -> None:
        for value in ("/tmp/repo", "./repo", "../repo", "~/repo", "C:\\repo"):
            self.assertIsNone(remote_auth_target(value), value)

    def test_non_github_host_is_provider_neutral(self) -> None:
        target = remote_auth_target("https://gitlab.example/team/repo.git")
        self.assertIsNotNone(target)
        self.assertEqual(target.host, "gitlab.example")
        self.assertEqual(target.provider, "Other Git host")
        self.assertFalse(target.supports_gui_auth)

    def test_browser_login_and_helper_arguments_are_non_shell(self) -> None:
        self.assertEqual(
            github_login_args("github.com", "https"),
            ["auth", "login", "--hostname", "github.com", "--git-protocol", "https", "--web"],
        )
        self.assertEqual(
            github_login_args("github.com", "ssh"),
            ["auth", "login", "--hostname", "github.com", "--git-protocol", "ssh", "--web", "--skip-ssh-key"],
        )
        self.assertEqual(github_setup_git_args("github.com"), ["auth", "setup-git", "--hostname", "github.com"])
        self.assertEqual(
            github_status_args("github.com"),
            ["auth", "status", "--hostname", "github.com", "--active", "--no-refresh"],
        )
        self.assertEqual(
            github_logout_args("github.com", "brunonlinespace"),
            ["auth", "logout", "--hostname", "github.com", "--user", "brunonlinespace"],
        )

    def test_status_parser_and_token_redaction(self) -> None:
        output = """github.com\n  ✓ Logged in to github.com account brunonlinespace (keyring)\n  - Active account: true\n  - Git operations protocol: https\n  - Token: super-secret\n"""
        status = parse_github_status(output, 0)
        self.assertTrue(status.authenticated)
        self.assertEqual(status.login, "brunonlinespace")
        self.assertEqual(status.protocol, "https")
        self.assertNotIn("super-secret", status.detail)
        self.assertIn("Token: [hidden]", status.detail)
        self.assertNotIn("super-secret", sanitize_auth_output(output))

    def test_common_authentication_errors_are_recognised(self) -> None:
        self.assertTrue(is_remote_authentication_error("remote: Invalid username or token. Password authentication is not supported for Git operations."))
        self.assertTrue(is_remote_authentication_error("fatal: Authentication failed for 'https://github.com/x/y/'"))
        self.assertFalse(is_remote_authentication_error("fatal: couldn't find remote ref missing-branch"))


if __name__ == "__main__":
    unittest.main()
