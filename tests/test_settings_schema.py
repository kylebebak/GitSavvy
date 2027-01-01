import json

import sublime
from unittesting import DeferrableTestCase

PACKAGE = "Packages/GitSavvy"


class TestSettingsSchema(DeferrableTestCase):
    def test_describes_all_settings_and_their_defaults(self):
        contributions = json.loads(sublime.load_resource(f"{PACKAGE}/sublime-package.json"))["contributions"]
        schema = contributions["settings"][0]["schema"]["properties"]
        settings = sublime.decode_value(sublime.load_resource(f"{PACKAGE}/GitSavvy.sublime-settings"))
        self.assertEqual(sorted(schema), sorted(settings))
        defaults = {name: value["default"] for name, value in schema.items() if "default" in value}
        self.assertEqual(defaults, {name: settings[name] for name in defaults})
        colors = {name: sorted(value) for name, value in settings["colors"].items()}
        self.assertEqual(sorted(schema["colors"]["properties"]), sorted(colors))
