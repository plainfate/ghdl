"""End-to-end CLI tests (subprocess, no network).

These catch the class of bug that only shows up in a packaged/real process:
wrong entry point, broken help rendering, and — most importantly — a console
whose encoding cannot represent Chinese.
"""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(args, encoding=None, extra_env=None):
    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT
    env.pop("PYTHONIOENCODING", None)
    if encoding:
        env["PYTHONIOENCODING"] = encoding
    if extra_env:
        env.update(extra_env)
    return subprocess.run([sys.executable, "-m", "ghdl", *args], cwd=ROOT, env=env,
                          capture_output=True, timeout=120)


class CliSmokeTest(unittest.TestCase):
    def test_version(self):
        result = run(["--version"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"ghdl 1.", result.stdout)

    def test_no_arguments_prints_quick_start(self):
        result = run([])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"ghdl", result.stdout)

    def test_help_lists_the_common_flags(self):
        result = run(["get", "--help"])
        self.assertEqual(result.returncode, 0, result.stderr)
        for flag in (b"--mirror", b"--threads", b"--dest", b"--retry-failed"):
            self.assertIn(flag, result.stdout)

    def test_help_all_covers_advanced_flags(self):
        result = run(["--help-all"])
        self.assertEqual(result.returncode, 0, result.stderr)
        for flag in (b"--chunk-size", b"--name-policy", b"--control-file"):
            self.assertIn(flag, result.stdout)

    def test_chinese_output_survives_a_non_utf8_console(self):
        """Windows redirects stdout with the locale encoding (cp1252, GBK…).

        Printing the Chinese help there used to raise UnicodeEncodeError and
        abort with exit code 1 — this is the regression that broke CI.
        """
        result = run(["--help-all"], encoding="cp1252")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertNotIn(b"UnicodeEncodeError", result.stderr)

    def test_english_switch(self):
        result = run(["--lang", "en", "--help-all"], encoding="cp1252")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))

    def test_init_writes_a_loadable_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "ghdl.toml")
            result = run(["init", target])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(os.path.exists(target))

            from ghdl import config

            with open(target, encoding="utf-8") as handle:
                text = handle.read()
            # The fallback parser must read back what the template writes,
            # including its multi-line arrays (Python 3.10 has no tomllib).
            data = config.validate(config._mini_toml(text))
            self.assertEqual(data["mirrors"], ["gh-proxy.org", "gh-proxy.com"])
            self.assertEqual(data["mirror_strategy"], "failover")


if __name__ == "__main__":
    unittest.main()
