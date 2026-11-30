"""Harness P0-1：工具清单与能力 profile 契约测试。"""
from django.test import SimpleTestCase, override_settings

from apps.creation.assistant import runner, tools
from apps.creation.assistant import tool_manifest as M


class ManifestCoverageTests(SimpleTestCase):
    def test_all_registered_tools_have_manifest(self):
        self.assertEqual(M.missing_manifests(), set())
        self.assertEqual(len(M.manifest_names()), 40)
        self.assertEqual(len(set(M.manifest_names())), 40)

    def test_manifests_match_registered_tools(self):
        self.assertEqual(set(M.manifest_names()), set(tools._TOOLS))

    def test_unknown_tool_is_not_guessed(self):
        self.assertIsNone(M.manifest_for("not_a_tool"))
        self.assertIsNone(M.manifest_payload("not_a_tool"))

    def test_manifest_hash_is_order_independent_and_stable(self):
        names = ["propose_shot_edit", "get_scene", "request_generation"]
        first = M.manifest_hash(names)
        self.assertEqual(first, M.manifest_hash(list(reversed(names))))
        self.assertEqual(first, M.manifest_hash(names))
        self.assertEqual(len(first), 64)
        int(first, 16)  # 合法十六进制

    def test_manifest_hash_changes_with_surface(self):
        base = M.manifest_hash(["get_scene", "propose_shot_edit"])
        extra = M.manifest_hash(["get_scene", "propose_shot_edit", "get_outline"])
        self.assertNotEqual(base, extra)

    def test_unknown_name_hash_does_not_invent_metadata(self):
        self.assertEqual(M.manifest_hash(["not_a_tool"]),
                         M.manifest_hash(["not_a_tool"]))
        self.assertEqual(len(M.manifest_hash(["not_a_tool"])), 64)

    def test_manifest_payload_is_json_friendly(self):
        payload = M.manifest_payload("propose_shot_delete")
        self.assertIsInstance(payload["profile_tags"], list)
        self.assertEqual(payload["category"], "proposal")
        self.assertEqual(payload["effect"], "write")
        self.assertEqual(payload["risk"], "critical")


class ManifestSemanticsTests(SimpleTestCase):
    def test_every_manifest_has_valid_enums_and_version(self):
        for manifest in M._MANIFESTS:
            self.assertIn(manifest.category, M.CATEGORIES)
            self.assertIn(manifest.risk, M.RISKS)
            self.assertIn(manifest.effect, M.EFFECTS)
            self.assertIn(manifest.cost_hint, M.COST_HINTS)
            self.assertIn("admin", manifest.profile_tags)
            self.assertGreater(manifest.timeout_s, 0)
            self.assertEqual(manifest.version, 1)

    def test_proposal_tools_only_create_pending_proposals(self):
        manifest = M.manifest_for("propose_outline_edit")
        self.assertEqual(manifest.category, "proposal")
        self.assertEqual(manifest.effect, "write")
        self.assertFalse(manifest.requires_confirmation)
        self.assertFalse(manifest.idempotent)
        self.assertTrue(manifest.reversible)

    def test_delete_is_critical(self):
        self.assertEqual(M.manifest_for("propose_shot_delete").risk, "critical")

    def test_generation_is_costly_and_irreversible(self):
        manifest = M.manifest_for("request_generation")
        self.assertEqual(manifest.category, "generate")
        self.assertEqual(manifest.effect, "cost")
        self.assertEqual(manifest.cost_hint, "billing")
        self.assertTrue(manifest.requires_confirmation)
        self.assertFalse(manifest.reversible)

    def test_direct_memory_write_needs_confirmation(self):
        manifest = M.manifest_for("memory_save")
        self.assertEqual(manifest.effect, "write")
        self.assertTrue(manifest.requires_confirmation)
        self.assertFalse(manifest.reversible)


class ProfileTests(SimpleTestCase):
    def names(self, profile, specs=None):
        return {spec["name"] for spec in M.tool_specs_for(profile, specs)}

    def test_profile_names(self):
        self.assertEqual(M.profile_names(),
                         ("chat", "script", "storyboard", "generation", "review", "admin"))

    def test_every_profile_is_subset_of_default_surface(self):
        default = {spec["name"] for spec in tools.tool_specs()}
        for profile in M.profile_names():
            names = self.names(profile)
            self.assertTrue(names, profile)
            self.assertLessEqual(names, default, profile)

    def test_admin_equals_default_surface(self):
        default = {spec["name"] for spec in tools.tool_specs()}
        self.assertEqual(self.names("admin"), default)

    def test_generation_profile_has_no_proposal_write_tools(self):
        names = self.names("generation")
        self.assertIn("request_generation", names)
        self.assertNotIn("propose_outline_edit", names)
        self.assertNotIn("propose_change_set", names)
        self.assertNotIn("request_generation", self.names("script"))

    @override_settings(ENABLE_CHANGE_SETS=True)
    def test_script_profile_has_proposals(self):
        names = self.names("script")
        self.assertIn("propose_outline_edit", names)
        self.assertIn("propose_change_set", names)
        self.assertIn("story_asset_propose", names)

    def test_unknown_profile_returns_empty(self):
        self.assertEqual(M.tool_specs_for("not_a_profile"), [])
        self.assertEqual(M.tool_specs_for("not_a_profile", [{"name": "get_scene"}]), [])

    def test_unknown_specs_fail_closed(self):
        specs = [{"name": "get_scene"}, {"name": "custom_tool"}]
        self.assertEqual(self.names("chat", specs), {"get_scene"})


class RunnerProfileWiringTests(SimpleTestCase):
    def setUp(self):
        self.specs = [
            {"name": "get_scene"},
            {"name": "request_generation"},
            {"name": "propose_outline_edit"},
        ]

    @override_settings(ENABLE_HARNESS_TOOL_PROFILES=False)
    def test_flag_off_is_passthrough(self):
        self.assertEqual(runner._apply_tool_profile(self.specs), self.specs)

    @override_settings(ENABLE_HARNESS_TOOL_PROFILES=True, HARNESS_TOOL_PROFILE="generation")
    def test_flag_on_filters_by_profile(self):
        names = [spec["name"] for spec in runner._apply_tool_profile(self.specs)]
        self.assertEqual(names, ["get_scene", "request_generation"])

    @override_settings(ENABLE_HARNESS_TOOL_PROFILES=True, HARNESS_TOOL_PROFILE="not_a_profile")
    def test_unknown_profile_fails_closed(self):
        self.assertEqual(runner._apply_tool_profile(self.specs), [])

    @override_settings(ENABLE_HARNESS_TOOL_PROFILES=True, HARNESS_TOOL_PROFILE="")
    def test_blank_profile_defaults_to_admin(self):
        self.assertEqual(len(runner._apply_tool_profile(self.specs)), len(self.specs))

    @override_settings(ENABLE_HARNESS_TOOL_PROFILES=True, HARNESS_TOOL_PROFILE="generation")
    def test_registry_tool_without_manifest_is_excluded(self):
        specs = self.specs + [{"name": "custom_registry_tool"}]
        names = {spec["name"] for spec in runner._apply_tool_profile(specs)}
        self.assertNotIn("custom_registry_tool", names)
