from unittesting import DeferrableTestCase

from GitSavvy.core.commands.remote import parse_url_from_clipboard
from GitSavvy.tests.parameterized import parameterized as p


class TestGsCloneHelper(DeferrableTestCase):
    @p.expand(
        [
            ("git://github.com/timbrel/GitSavvy.git", "git://github.com/timbrel/GitSavvy.git"),
            ("git@github.com:divmain/GitSavvy.git", "git@github.com:divmain/GitSavvy.git"),
            ("https://github.com/timbrel/GitSavvy.git", "https://github.com/timbrel/GitSavvy.git"),
            ("https://github.com/timbrel/GitSavvy", "https://github.com/timbrel/GitSavvy.git"),
            (
                "https://github.com/timbrel/GitSavvy/issues?q=is%3Aissue+is%3Aopen+sort%3Aupdated-desc",
                "https://github.com/timbrel/GitSavvy.git",
            ),
            (
                "https://github.com/timbrel/GitSavvy/blob/master/core/git_command.py",
                "https://github.com/timbrel/GitSavvy.git",
            ),
            ("", ""),
            ("https://github.com", ""),
            ("https://github.com/", ""),
            ("https://github.com/timbrel", ""),
            ("https://github.com/timbrel/", ""),
            (
                "https://bitbucket.org/mdaloia/sublime-compare-side-by-side/src/master/",
                "https://bitbucket.org/mdaloia/sublime-compare-side-by-side.git",
            ),
        ]
    )
    def test_parse_url_from_clipboard(self, IN, OUT):
        self.assertEqual(OUT, parse_url_from_clipboard(IN))
