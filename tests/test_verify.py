"""All verification tests use ephemeral local files. No real checkpoints."""

import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quorum.verify import SUPPORTED, check_files


def sha(data):
    return hashlib.sha256(data).hexdigest()


class UnsupportedHostTests(unittest.TestCase):
    @patch("quorum.verify.SUPPORTED", False)
    def test_unsupported_host_is_explicit_and_never_opens_files(self):
        with patch("quorum.verify.os.open") as opener:
            result = check_files(Path("."), {"weights-1": sha(b"test")})
            opener.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertIn("POSIX", result["error"])
        self.assertEqual(result["files"], [{"name": "weights-1", "status": "unsafe"}])


@unittest.skipUnless(SUPPORTED, "Requires POSIX directory descriptors")
class IntegrityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "weights-1.bin"
        self.path.write_bytes(b"test payload")
        self.manifest = {self.path.name: sha(b"test payload")}

    def test_empty_payload_and_multiblock_digest(self):
        before = bytes(range(256)) * 12001
        self.path.write_bytes(before)
        (self.root / "_empty").touch()
        entries = {"_empty": sha(b""), self.path.name: sha(before)}
        report = check_files(self.root, entries)
        self.assertEqual(
            report,
            {
                "ok": True,
                "files": [
                    {"name": "_empty", "status": "match"},
                    {"name": self.path.name, "status": "match"},
                ],
            },
        )
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(set(p.name for p in self.root.iterdir()), set(entries))

    def test_mixed_statuses_preserve_order_and_skip_special_files(self):
        (self.root / "linked").symlink_to(self.path)
        (self.root / "folder").mkdir()
        (self.root / "broken").symlink_to(self.root / "absent")
        (self.root / "bad").write_bytes(b"different")
        os.mkfifo(self.root / "pipe")
        entries = {
            name: sha(b"test payload")
            for name in ("linked", "bad", "absent", "broken", "folder", "pipe", self.path.name)
        }
        result = check_files(self.root, entries)
        self.assertFalse(result["ok"])
        self.assertEqual([f["name"] for f in result["files"]], list(entries))
        self.assertEqual(
            [f["status"] for f in result["files"]],
            ["unsafe", "mismatch", "missing", "unsafe", "unsafe", "unsafe", "match"],
        )

    def test_invalid_manifest_rejected_before_open(self):
        names = [
            "",
            ".",
            "..",
            "a..b",
            "/file",
            "a/b",
            "a\\b",
            ".hidden",
            "data\0",
            "résumé",
            "name\n",
            "a b",
            2,
        ]
        invalid = [None, {}, [], *[{**self.manifest, n: sha(b"")} for n in names]]
        invalid.extend(
            {"safe": v} for v in [None, True, 0, "", "f" * 63, "f" * 65, "A" * 64, "z" * 64]
        )
        with patch("quorum.verify.os.open") as opener:
            for obj in invalid:
                with self.subTest(obj=obj), self.assertRaises(ValueError):
                    check_files(self.root, obj)
            opener.assert_not_called()

    def test_refuse_linked_directory_linked_parent_and_traversal(self):
        child = self.root / "child"
        child.mkdir()
        (child / self.path.name).write_bytes(b"test payload")
        alias = self.root / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        for path in (alias, alias / "child", child / ".."):
            with self.subTest(path=path):
                result = check_files(path, self.manifest)
                self.assertEqual(result["files"][0]["status"], "unsafe")
                self.assertFalse(result["ok"])

    def test_unreadable_file_or_missing_directory(self):
        with patch("quorum.verify.os.read", side_effect=PermissionError):
            result = check_files(self.root, self.manifest)
            self.assertEqual(result["files"][0]["status"], "unreadable")
        result = check_files(self.root / "missing", self.manifest)
        self.assertEqual(result["files"][0]["status"], "missing")

    def test_replacement_while_hashing_is_detected_even_with_identical_data(self):
        alternate = self.root / "replacement"
        alternate.write_bytes(self.path.read_bytes())
        read = os.read

        def replace_after_first_read(fd, size):
            block = read(fd, size)
            if block:
                alternate.replace(self.path)
            return block

        with patch("quorum.verify.os.read", side_effect=replace_after_first_read):
            report = check_files(self.root, self.manifest)
        self.assertEqual(report["files"][0]["status"], "changed")
        self.assertFalse(report["ok"])


if __name__ == "__main__":
    unittest.main()
