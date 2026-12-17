"""Offline regression checks, not evidence of ChatGPT runtime behavior."""

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import validate_skills as skills
from validate_inventory import check_inventory

CONTRACT = json.loads(skills.CONTRACT_PATH.read_text())
COMMIT_TOOLS = ["commit_ampliflow_change", "commit_destructive_ampliflow_change"]


def tool(name):
    return {
        "name": name,
        "title": name.replace("_", " ").title(),
        "description": "Synthetic compact AmpliFlow tool",
        "inputSchema": {"type": "object"},
    }


def page(names, cursor=None, next_cursor=None):
    result = {"tools": [tool(name) for name in names]}
    if next_cursor is not None:
        result["nextCursor"] = next_cursor
    return {"params": {} if cursor is None else {"cursor": cursor}, "result": result}


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.names = sorted(CONTRACT["supported_dispatchers"] + COMMIT_TOOLS)
        midpoint = max(1, len(self.names) // 2)
        self.capture = {
            "pages": [
                page(self.names[:midpoint], next_cursor="next"),
                page(self.names[midpoint:], cursor="next"),
            ]
        }

    def test_global_catalog_covers_tools_not_underlying_operations(self):
        errors, coverage = check_inventory(self.capture, CONTRACT)
        self.assertEqual(errors, [])
        self.assertEqual(coverage["reviewing-project-tasks"]["missing_required_dispatchers"], [])
        self.assertIn("list_projects", coverage["reviewing-project-tasks"]["operations_require_runtime_catalog"])
        self.assertNotIn("list_projects", self.names)
        self.assertEqual(set(self.names), {
            "ampliflow_catalog", "ampliflow_query", "ampliflow_skills", "ampliflow_prepare_change",
            "commit_ampliflow_change", "commit_destructive_ampliflow_change",
        })

    def test_prefix_without_final_page_fails(self):
        self.capture["pages"].pop()
        errors, _ = check_inventory(self.capture, CONTRACT)
        self.assertTrue(any("incomplete" in error for error in errors))

    def test_complete_but_filtered_catalog_reports_exact_missing_dispatcher(self):
        capture = {"pages": [page([name for name in self.names if name != "ampliflow_query"])]}
        errors, coverage = check_inventory(capture, CONTRACT)
        self.assertTrue(errors)
        self.assertEqual(coverage["reviewing-project-tasks"]["missing_required_dispatchers"], ["ampliflow_query"])

    def test_legacy_tools_cannot_substitute_for_global_catalog(self):
        names = [name for name in self.names if name != "ampliflow_catalog"] + ["ampliflow_tasks"]
        errors, coverage = check_inventory({"pages": [page(names)]}, CONTRACT)
        self.assertTrue(errors)
        self.assertEqual(coverage["reviewing-project-tasks"]["missing_required_dispatchers"], ["ampliflow_catalog"])

    def test_missing_commit_tool_fails_confirmed_write_inventory(self):
        names = [name for name in self.names if name != "commit_destructive_ampliflow_change"]
        errors, _ = check_inventory({"pages": [page(names)]}, CONTRACT)
        self.assertTrue(any("missing commit tools" in error for error in errors), errors)

    def test_operation_id_as_top_level_tool_is_rejected(self):
        capture = {"pages": [page(self.names + ["list_projects"])]}
        errors, _ = check_inventory(capture, CONTRACT)
        self.assertTrue(any("operation IDs as top-level tools" in error for error in errors))

    def test_more_than_30_top_level_tools_is_rejected(self):
        names = [f"ampliflow_extra_{index}" for index in range(31)]
        errors, _ = check_inventory({"pages": [page(names)]}, CONTRACT)
        self.assertTrue(any("30-tool" in error for error in errors))

    def test_bad_cursor_and_duplicate_and_extra_page_fail(self):
        wrong_cursor = copy.deepcopy(self.capture)
        wrong_cursor["pages"][1]["params"]["cursor"] = "wrong"
        duplicate = {"pages": [page(self.names + [self.names[0]])]}
        extra = {"pages": [page(self.names), page([])]}
        repeated = {"pages": [page([], next_cursor="same"), page([], cursor="same", next_cursor="same")]}
        for capture in (wrong_cursor, duplicate, extra, repeated):
            with self.subTest(capture=capture):
                errors, _ = check_inventory(capture, CONTRACT)
                self.assertTrue(errors)

    def test_malformed_input_fails_without_traceback(self):
        malformed = (
            None,
            [],
            {},
            {"pages": []},
            {"pages": [None]},
            {"pages": [{"params": {}, "result": {"tools": [None]}}]},
            {"pages": [{"params": {}, "error": {"code": 401}}]},
        )
        for capture in malformed:
            with self.subTest(capture=capture):
                errors, _ = check_inventory(capture, CONTRACT)
                self.assertTrue(errors)

    def test_cli_exit_codes_and_scope_warning(self):
        script = Path(__file__).with_name("validate_inventory.py")
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "capture.json"
            for capture, expected in ((self.capture, 0), ({"pages": [page([])]}, 1), (None, 1)):
                path.write_text(json.dumps(capture))
                result = subprocess.run(
                    [sys.executable, "-B", str(script), str(path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                if expected == 0:
                    self.assertIn("does not prove operation catalog coverage", result.stdout)

    def test_null_cursor_is_not_end_of_catalog(self):
        capture = {"pages": [page(self.names)]}
        capture["pages"][0]["result"]["nextCursor"] = None
        self.assertTrue(check_inventory(capture, CONTRACT)[0])

    def test_empty_string_cursor_is_opaque_and_followed(self):
        capture = {"pages": [page(self.names[:3], next_cursor=""), page(self.names[3:], cursor="")]}
        self.assertEqual(check_inventory(capture, CONTRACT)[0], [])

    def test_invalid_descriptor_fails(self):
        for field, value in (("name", ""), ("inputSchema", []), ("description", None)):
            capture = copy.deepcopy(self.capture)
            capture["pages"][0]["result"]["tools"][0][field] = value
            self.assertTrue(check_inventory(capture, CONTRACT)[0])


class SkillDiscoveryTests(unittest.TestCase):
    def test_normal_resource_is_declared_consistently(self):
        endpoint = "https://mcp.ampliflow.com/mcp"
        mcp = json.loads((skills.ROOT / "mcp.json").read_text())
        self.assertEqual(mcp["mcpServers"], {
            "ampliflow": {"type": "streamable-http", "url": endpoint},
        })
        self.assertEqual(CONTRACT["endpoint"], endpoint)
        for name in CONTRACT["skills"]:
            dependency = skills.ROOT / "skills" / name / "agents/openai.yaml"
            self.assertIn(f'url: "{endpoint}"', dependency.read_text())

    def test_dependencies_reject_beta_and_other_resource_variants(self):
        endpoint = "https://mcp.ampliflow.com/mcp"
        source = skills.DEPENDENCY_YAML
        current = CONTRACT["endpoint"]
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "openai.yaml"
            path.write_text(source.replace(current, endpoint))
            self.assertEqual(skills.validate_dependency(path), [])
            for url in (
                "https://mcp.example.com/mcp",
                "https://mcp.ampliflow.com/mcp-beta",
                endpoint + "/",
                endpoint + "?resource=beta",
                "https://user:secret@mcp.ampliflow.com/mcp",
            ):
                with self.subTest(url=url):
                    path.write_text(source.replace(current, url))
                    self.assertTrue(skills.validate_dependency(path))

    def test_package_rejects_beta_resources_and_additional_connections(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            root = Path(directory)
            shutil.copytree(skills.ROOT, root / "plugins/ampliflow", ignore=shutil.ignore_patterns("tests"))
            shutil.copytree(skills.ROOT.parents[1] / ".agents", root / ".agents")
            package = root / "plugins/ampliflow"
            path = package / "mcp.json"
            source = json.loads(path.read_text())
            for url in (
                "https://mcp.example.com/mcp",
                "https://mcp.ampliflow.com/mcp-beta",
                "https://mcp.ampliflow.com/mcp/",
            ):
                with self.subTest(url=url):
                    data = copy.deepcopy(source)
                    data["mcpServers"]["ampliflow"]["url"] = url
                    path.write_text(json.dumps(data))
                    self.assertTrue(skills.validate_package(package))
            source["mcpServers"]["extra"] = {
                "type": "streamable-http", "url": "https://mcp.ampliflow.com/mcp",
            }
            path.write_text(json.dumps(source))
            self.assertTrue(skills.validate_package(package))

    def test_each_skill_has_normal_dependency_and_operation_workflow(self):
        self.assertEqual(skills.validate(skills.ROOT), [])
        for name, spec in CONTRACT["skills"].items():
            root = skills.ROOT / "skills" / name
            self.assertEqual(skills.validate_dependency(root / "agents" / "openai.yaml"), [])
            text = (root / "SKILL.md").read_text()
            self.assertIn("## MCP normal availability", text)
            self.assertIn("## Operation workflow", text)
            self.assertIn('"mode":"catalog"', text)
            self.assertIn('"mode":"describe"', text)
            self.assertIn('"arguments":{}', text)
            self.assertNotIn('"mode":"query"', text)
            self.assertIn("get_authenticated_identity", spec["required_operations"])
            self.assertIn("optional_operations", spec)
            for reference in spec.get("references", []):
                self.assertTrue((root / "references" / reference).is_file())
                self.assertIn(f"`references/{reference}`", text)

    def test_focused_skills_define_explicit_read_bounds(self):
        focused = [name for name in CONTRACT["skills"] if name != "using-ampliflow"]
        for name in focused:
            with self.subTest(skill=name):
                text = (skills.ROOT / "skills" / name / "SKILL.md").read_text()
                self.assertIn("## Read bounds", text)
                self.assertRegex(text, r"at most \d+|maximum of \d+")

    def test_portfolio_reads_are_scoped_to_selected_refs_and_needed_timeline(self):
        text = (skills.ROOT / "skills" / "reviewing-project-portfolio" / "SKILL.md").read_text()
        self.assertIn("with only those selected refs", text)
        self.assertIn("only when the user asks about schedule, date exposure, or trends", text)
        self.assertRegex(text, r"list_project_timeline` accepts no filters.*subset, skip")
        self.assertRegex(text, r"explicitly .*entire accessible portfolio.*list_project_timeline.*arguments: \{\}")

    def test_task_links_require_a_scoped_parent_lookup(self):
        text = (skills.ROOT / "skills/reviewing-project-tasks/SKILL.md").read_text()
        self.assertRegex(text, r"list_project_summaries.*`project_refs`.*only the selected project ref")
        self.assertRegex(text, r"`project_id`.*`project_ref` matches exactly.*omit the link")

    def test_control_version_ref_comes_from_the_selected_standard_row(self):
        text = (skills.ROOT / "skills/reviewing-risks-and-controls/SKILL.md").read_text()
        self.assertRegex(text, r"list_control_standards.*`ref` as `version_ref` to `list_standard_controls`")

    def test_task_blocker_reads_are_optional_bounded_and_metadata_only(self):
        name = "reviewing-project-tasks"
        text = (skills.ROOT / "skills" / name / "SKILL.md").read_text()
        optional = CONTRACT["skills"][name]["optional_operations"]
        self.assertEqual(
            optional,
            {
                "list_project_summaries": "ampliflow_query",
                "list_task_comments": "ampliflow_query",
                "list_task_subtasks": "ampliflow_query",
                "list_task_attachments": "ampliflow_query",
            },
        )
        self.assertIn("at most 5 selected tasks", text)
        self.assertIn("attachment rows as metadata only", text)
        self.assertIn("Never download, open, export", text)

    def test_missing_router_reference_is_rejected(self):
        name = "using-ampliflow"
        path = skills.ROOT / "skills" / name / "SKILL.md"
        spec = copy.deepcopy(CONTRACT["skills"][name])
        spec["references"].append("missing-reference.md")
        errors = skills.validate_skill(path, name, spec, skills.supported_operation_mappings(CONTRACT))
        self.assertTrue(any("missing declared reference" in error for error in errors), errors)

    def test_unknown_operation_wrong_mapping_and_direct_call_are_rejected(self):
        name = "reviewing-project-tasks"
        source = (skills.ROOT / "skills" / name / "SKILL.md").read_text()
        spec = CONTRACT["skills"][name]
        supported = skills.supported_operation_mappings(CONTRACT)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "SKILL.md"
            cases = (
                source + "\n| `get_unknown` | `ampliflow_tasks` | Unsupported |\n",
                source.replace("| `list_projects` | `ampliflow_query` |", "| `list_projects` | `ampliflow_tasks` |"),
                source + "\nCall `list_projects`.\n",
            )
            for text in cases:
                path.write_text(text)
                errors = skills.validate_skill(path, name, spec, supported)
                self.assertTrue(any("operation" in error for error in errors), errors)

    def test_write_modes_and_commit_calls_are_rejected(self):
        name = "reviewing-checklists"
        source = (skills.ROOT / "skills" / name / "SKILL.md").read_text()
        spec = CONTRACT["skills"][name]
        supported = skills.supported_operation_mappings(CONTRACT)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "SKILL.md"
            cases = (
                source + '\nCall `ampliflow_checklists` with `{"mode":"prepare","operation":"start_checklist","arguments":{}}`.\n',
                source + "\nCall `commit_ampliflow_change`.\n",
                source + "\nCall `commit_destructive_ampliflow_change`.\n",
            )
            for text in cases:
                path.write_text(text)
                errors = skills.validate_skill(path, name, spec, supported)
                self.assertTrue(any("write" in error or "commit" in error for error in errors), errors)

    def test_removed_operation_guidance_is_rejected(self):
        name = "reviewing-project-tasks"
        source = (skills.ROOT / "skills" / name / "SKILL.md").read_text()
        spec = CONTRACT["skills"][name]
        supported = skills.supported_operation_mappings(CONTRACT)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "SKILL.md"
            path.write_text(source.replace('"mode":"describe"', '"mode":"catalog"', 1))
            errors = skills.validate_skill(path, name, spec, supported)
            self.assertTrue(any("describe mode" in error for error in errors))

    def test_alternate_discovery_fallback_is_rejected(self):
        name = "reviewing-project-tasks"
        source = (skills.ROOT / "skills" / name / "SKILL.md").read_text()
        spec = CONTRACT["skills"][name]
        supported = skills.supported_operation_mappings(CONTRACT)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "SKILL.md"
            path.write_text(source + "\nUse host-provided discovery when a dispatcher is unavailable.\n")
            errors = skills.validate_skill(path, name, spec, supported)
            self.assertTrue(any("alternate tool-discovery fallback" in error for error in errors), errors)

    def test_missing_or_wrong_dependency_rejected(self):
        source = skills.ROOT / "skills" / "reviewing-project-tasks" / "agents" / "openai.yaml"
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "openai.yaml"
            path.write_text(source.read_text())
            self.assertEqual(skills.validate_dependency(path), [])
            path.write_text(source.read_text().replace("https://mcp.ampliflow.com/mcp", "https://wrong.example/unsupported"))
            self.assertTrue(skills.validate_dependency(path))

    def test_package_version_marks_coordinated_feature_candidate(self):
        plugin = json.loads((skills.ROOT / "plugin.json").read_text())
        self.assertEqual(plugin["version"], "0.11.1")


if __name__ == "__main__":
    unittest.main()
