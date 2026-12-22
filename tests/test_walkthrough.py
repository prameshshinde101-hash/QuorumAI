"""The standalone demo should work without a server or external assets."""

import unittest
from html.parser import HTMLParser

from tools.build_walkthrough import OUTPUT, build


class Resources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.dependencies = []
        self.ids = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if "src" in fields or tag == "link":
            self.dependencies.append(fields)
        if "id" in fields:
            self.ids.append(fields["id"])


class WalkthroughTests(unittest.TestCase):
    def test_published_artifact_matches_source(self):
        self.assertTrue(
            build().encode("utf-8") == OUTPUT.read_bytes(),
            "Update the offline demo with python -m tools.build_walkthrough",
        )

    def test_no_external_assets_or_duplicate_ids(self):
        parser = Resources()
        parser.feed(build())
        parser.close()
        self.assertFalse(parser.dependencies)
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        self.assertIn("stepsNav", parser.ids)
        self.assertIn("agentEvidence", parser.ids)
