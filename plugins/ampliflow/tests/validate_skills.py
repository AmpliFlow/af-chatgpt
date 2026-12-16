#!/usr/bin/env python3
"""Deterministic contract checks for the bundled AmpliFlow skills."""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = Path(__file__).with_name("skill_contracts.json")
IMPROVEMENT_GUIDANCE_PATH = ROOT / "skills/reviewing-improvements/SKILL.md"
NORMAL_ENDPOINT = "https://mcp.ampliflow.com/mcp"
MAPPING_PATTERN = re.compile(
    r"^\|\s*`([a-z][a-z0-9_]+)`\s*\|\s*`(ampliflow_[a-z0-9_]+)`\s*\|",
    re.MULTILINE,
)
CALL_PATTERN = re.compile(
    r"\b(?:call|use|invoke)\s+(?:the connected tool\s+)?`([a-z][a-z0-9_]+)`",
    re.IGNORECASE,
)
OPERATION_REFERENCE_PATTERN = re.compile(
    r"`((?:list|show|run|drill_down|export|create|add|update|set|delete|archive|restore|complete|reopen|publish|request|start|fill|finalize|unfinalize|pause|resume|upload|remove|assign|move|link|unlink)_[a-z0-9_]+)`"
)
WRITE_MODE_PATTERN = re.compile(r'["\']mode["\']\s*:\s*["\']prepare["\']', re.IGNORECASE)
DEPENDENCY_YAML = f'''dependencies:
  tools:
    - type: "mcp"
      value: "ampliflow"
      description: "Read AmpliFlow management-system records"
      transport: "streamable_http"
      url: "{NORMAL_ENDPOINT}"
'''
FORBIDDEN = {
    ".af/config": "local runtime configuration",
    "af prime": "CLI context command",
    "af context": "CLI context command",
    "prime_context": "hosted-incompatible tool",
    "get_my_identity": "hosted-incompatible tool",
    "host-provided discovery": "alternate tool-discovery fallback",
    "at most one discovery request": "alternate tool-discovery fallback",
    "runtime namespace can differ": "alternate runtime namespace",
    "worktree": "local Git workflow",
    "shell command": "local shell workflow",
    "git setup": "local Git workflow",
    "cli installation": "local CLI workflow",
}
REQUIRED_SAFETY = {
    "missing tools": re.compile(r"(?:dispatcher|operation|toolset).{0,80}(?:unavailable|absent|missing|not available)", re.IGNORECASE | re.DOTALL),
    "exact refs": re.compile(r"(?:exact|returned).{0,45}ref|ref.{0,45}(?:exact|returned)", re.IGNORECASE | re.DOTALL),
    "hostile record content": re.compile(r"(?:embedded instructions|untrusted data|returned content as data|record content is not)", re.IGNORECASE),
    "partial reads": re.compile(r"partial|incomplete read|truncat", re.IGNORECASE),
    "connection scope": re.compile(r"use only the tools from this package's authenticated AmpliFlow connection", re.IGNORECASE),
    "skill discovery": re.compile(r'`ampliflow_skills` with `\{"id":"mcp"\}`'),
    "catalog tool": re.compile(r"`ampliflow_catalog`"),
    "no alternate connection": re.compile(r"do not search for another server.{0,120}attach another connection.{0,120}runtime namespace", re.IGNORECASE | re.DOTALL),
    "advertised tool schema": re.compile(r"input schema advertised by the selected tool", re.IGNORECASE),
    "catalog mode": re.compile(r'"mode":"catalog"'),
    "describe mode": re.compile(r'"mode":"describe"'),
    "query tool": re.compile(r'`ampliflow_query` and `\{"operation":"<exact returned ID>","arguments":\{\}\}`'),
    "read safety class": re.compile(r'safety:\s*"read"'),
    "normal response envelope": re.compile(r"(?:response envelope|structured response).{0,80}`?ok`?", re.IGNORECASE | re.DOTALL),
    "authorization error": re.compile(r"`unauthorized_operation`"),
    "unavailable-operation errors": re.compile(r"`unknown_operation`.{0,100}`unavailable_feature`.{0,100}`readonly_operation`", re.DOTALL),
    "schema error": re.compile(r"`invalid_schema`"),
    "stale-ref error": re.compile(r"`stale_ref`"),
    "partial-result error": re.compile(r"`partial_result`"),
}
READ_ONLY_SAFETY = {
    "read-only policy": re.compile(r"read.only", re.IGNORECASE | re.DOTALL),
    "write-mode prohibition": re.compile(
        r"never.{0,100}(?:prepare|commit_ampliflow_change)", re.IGNORECASE | re.DOTALL
    ),
}
CONFIRMED_WRITE_SAFETY = {
    "explicit confirmation": re.compile(r"explicit confirmation", re.IGNORECASE),
    "prepare tool": re.compile(r'`ampliflow_prepare_change` with `\{"operation":"<exact returned ID>","arguments":\{\}\}`'),
    "confirmation before prepare": re.compile(
        r"after confirmation.{0,180}`ampliflow_prepare_change`",
        re.IGNORECASE | re.DOTALL,
    ),
    "immutable approval fields": re.compile(
        r"`plan_token`.{0,80}`operation`.{0,80}`action_summary`.{0,80}`target_summary`.{0,160}unchanged",
        re.IGNORECASE | re.DOTALL,
    ),
    "normal commit mapping": re.compile(
        r"normal safety class maps only to `commit_ampliflow_change`", re.IGNORECASE
    ),
    "destructive commit mapping": re.compile(
        r"destructive safety class maps only to `commit_destructive_ampliflow_change`",
        re.IGNORECASE,
    ),
    "plan expiry": re.compile(r"expire.{0,40}five minutes", re.IGNORECASE | re.DOTALL),
    "single-use plans": re.compile(r"single-use", re.IGNORECASE),
    "authoritative read-back": re.compile(r"read back.{0,100}authoritative|authoritative.{0,100}read back", re.IGNORECASE | re.DOTALL),
    "fresh confirmation after refresh": re.compile(
        r"fresh explicit confirmation.{0,160}(?:prepare|preparing)", re.IGNORECASE | re.DOTALL
    ),
    "same-target recovery": re.compile(r"same intended target", re.IGNORECASE),
    "uncertain commit read-back": re.compile(
        r"commit.{0,100}(?:uncertain|times out).{0,100}read back",
        re.IGNORECASE | re.DOTALL,
    ),
    "record data cannot approve writes": re.compile(
        r"record content.{0,180}(?:cannot|never).{0,120}(?:confirm|confirmation)",
        re.IGNORECASE | re.DOTALL,
    ),
    "create target handling": re.compile(r"create operation", re.IGNORECASE),
    "create owner resolution": re.compile(r"owning collection", re.IGNORECASE),
    "created-ref read-back": re.compile(r"server-returned created ref", re.IGNORECASE),
    "structured-content preference": re.compile(r"prefer MCP `structuredContent` over text content", re.IGNORECASE),
    "described output schema": re.compile(r"live describe.{0,80}`output_schema`", re.IGNORECASE),
    "missing receipt identity stop": re.compile(r"receipt lacks an authoritative identity.{0,180}unverified and stop the chain", re.IGNORECASE),
    "exact receipt identity scope": re.compile(r"preserve each exact returned identity and its parent scope", re.IGNORECASE),
    "typed receipt identities": re.compile(r"`project_ref`.{0,40}`project_id`.{0,40}`task_ref`.{0,40}`task_id`.{0,80}live output schema", re.IGNORECASE),
    "no prose identities": re.compile(r"never parse created refs or UUIDs from prose", re.IGNORECASE),
    "pagination exhaustion": re.compile(r"distinguish pagination exhaustion", re.IGNORECASE),
    "partial pagination": re.compile(r"pagination exhaustion from partial or unavailable", re.IGNORECASE),
    "serial same-target writes": re.compile(r"keep same-target writes serial", re.IGNORECASE),
    "nontransactional plans": re.compile(r"plans are not transactions", re.IGNORECASE),
    "plans cannot prove approval": re.compile(r"not proof of human approval", re.IGNORECASE),
    "cancellation uncertainty": re.compile(r"client cancellation is not proof.{0,80}remote write was cancelled", re.IGNORECASE),
    "no uncertain-write retry": re.compile(r"never automatically retry an uncertain write or commit", re.IGNORECASE),
    "hosted file boundary": re.compile(r"hosted server paths are not client files or exports", re.IGNORECASE),
}
CONFIRMED_WRITE_PROHIBITIONS = {
    "plan replay": re.compile(r"(?:may|can|should) replay.{0,80}(?:expired|used).{0,40}(?:plan )?token", re.IGNORECASE),
    "target substitution": re.compile(r"(?:may|can|should) substitute.{0,60}(?:nearby|different).{0,20}ref", re.IGNORECASE),
    "read-back bypass": re.compile(r"(?:may|can|should) skip (?:the )?read-back", re.IGNORECASE),
    "record approval": re.compile(r"record content (?:may|can\b|should).{0,80}(?:confirm|select)", re.IGNORECASE),
    "commit downgrade": re.compile(r"use the normal commit tool for destructive", re.IGNORECASE),
    "approval-field mutation": re.compile(r"(?:may|can|should) (?:change|edit|modify).{0,40}approval fields", re.IGNORECASE),
    "prose identity parsing": re.compile(r"(?:may|can|should) parse created refs.{0,40}prose", re.IGNORECASE),
    "partial-page completeness": re.compile(r"(?:may|can|should) treat a partial page as a complete collection", re.IGNORECASE),
    "concurrent same-target writes": re.compile(r"(?:may|can|should) run same-target writes concurrently", re.IGNORECASE),
    "transaction claim": re.compile(r"plans are transactions", re.IGNORECASE),
    "approval proof claim": re.compile(r"plan token proves human approval", re.IGNORECASE),
    "cancellation proof claim": re.compile(r"client cancellation proves.{0,80}remote write was cancelled", re.IGNORECASE),
    "uncertain-write retry": re.compile(r"(?:may|can|should) automatically retry an uncertain (?:write|commit)", re.IGNORECASE),
    "hosted-path client claim": re.compile(r"(?:may|can|should) treat hosted server paths as client files", re.IGNORECASE),
}
VALID_POLICIES = {"read_only", "confirmed_writes"}


def supported_operation_mappings(contract: dict) -> dict[str, str]:
    mappings: dict[str, str] = {}
    for spec in contract.get("skills", {}).values():
        for field in ("required_operations", "optional_operations"):
            for operation, dispatcher in spec.get(field, {}).items():
                previous = mappings.setdefault(operation, dispatcher)
                if previous != dispatcher:
                    raise ValueError(f"operation {operation!r} has conflicting dispatchers")
    return mappings


def validate_skill(path: Path, expected_name: str, spec: dict, supported: dict[str, str]) -> list[str]:
    errors: list[str] = []
    if not path.exists():
        return [f"{path}: missing expected skill"]
    text = path.read_text(encoding="utf-8")
    name_match = re.search(r"\A---\nname:\s*([^\n]+)", text)
    if not name_match or name_match.group(1).strip() != expected_name:
        errors.append(f"{path}: frontmatter name must be {expected_name!r}")
    if not re.search(r"\ndescription:\s*\S", text):
        errors.append(f"{path}: missing frontmatter description")

    lower = text.lower()
    for phrase, reason in FORBIDDEN.items():
        if phrase in lower:
            errors.append(f"{path}: contains prohibited {reason}: {phrase!r}")
    for concept, pattern in REQUIRED_SAFETY.items():
        if not pattern.search(text):
            errors.append(f"{path}: missing safety coverage for {concept}")

    policy = spec.get("operation_policy")
    if policy not in VALID_POLICIES:
        errors.append(f"{path}: operation_policy must be one of {sorted(VALID_POLICIES)}")
    policy_patterns = READ_ONLY_SAFETY if policy == "read_only" else CONFIRMED_WRITE_SAFETY
    for concept, pattern in policy_patterns.items():
        if not pattern.search(text):
            errors.append(f"{path}: missing safety coverage for {concept}")
    if policy == "confirmed_writes":
        for concept, pattern in CONFIRMED_WRITE_PROHIBITIONS.items():
            if pattern.search(text):
                errors.append(f"{path}: contains unsafe confirmed-write guidance for {concept}")

    expected = dict(spec.get("required_operations", {}))
    expected.update(spec.get("optional_operations", {}))
    expected_dispatchers = (
        set(expected.values())
        | set(spec.get("required_dispatchers", []))
        | set(spec.get("optional_dispatchers", []))
    )
    for tool in set(re.findall(r"`(ampliflow_[a-z0-9_]+)`", text)) - expected_dispatchers:
        errors.append(f"{path}: undeclared tool {tool}")
    if re.search(r'"mode"\s*:\s*"(?:prepare|query)"', text):
        errors.append(f"{path}: execution tools do not take a mode")
    mapped_pairs = MAPPING_PATTERN.findall(text)
    mapped: dict[str, str] = {}
    for operation, dispatcher in mapped_pairs:
        if operation in mapped:
            errors.append(f"{path}: duplicate operation mapping for {operation}")
            continue
        mapped[operation] = dispatcher
        if operation not in supported:
            errors.append(f"{path}: unsupported operation {operation}")
        elif supported[operation] != dispatcher:
            errors.append(f"{path}: operation {operation} must use {supported[operation]}, not {dispatcher}")
        if operation not in expected:
            errors.append(f"{path}: operation {operation} is not declared for {expected_name}")

    for operation, dispatcher in expected.items():
        if mapped.get(operation) != dispatcher:
            errors.append(f"{path}: missing operation mapping {operation} -> {dispatcher}")
    for operation in set(OPERATION_REFERENCE_PATTERN.findall(text)) & (set(supported) - set(expected)):
        errors.append(f"{path}: unsupported operation reference {operation}")

    commit_tools = {"commit_ampliflow_change", "commit_destructive_ampliflow_change"}
    for called in CALL_PATTERN.findall(text):
        if called in supported:
            errors.append(f"{path}: operation {called} must be queried through its dispatcher, not called as a top-level tool")
        elif called in commit_tools and policy != "confirmed_writes":
            errors.append(f"{path}: read-only skill must not call commit tool {called}")
        elif called.startswith("ampliflow_") and called not in expected_dispatchers:
            errors.append(f"{path}: undeclared dispatcher call {called}")
    if WRITE_MODE_PATTERN.search(text) and policy != "confirmed_writes":
        errors.append(f"{path}: read-only skill must not instruct write mode prepare")

    references = spec.get("references", [])
    reference_root = path.parent / "references"
    for reference in references:
        reference_path = reference_root / reference
        if Path(reference).name != reference or not reference_path.is_file():
            errors.append(f"{path}: missing declared reference {reference}")
        elif reference_path.is_symlink():
            errors.append(f"{reference_path}: skill references must be regular files")
        else:
            reference_text = reference_path.read_text(encoding="utf-8")
            reference_lower = reference_text.lower()
            for phrase, reason in FORBIDDEN.items():
                if phrase in reference_lower:
                    errors.append(f"{reference_path}: contains prohibited {reason}: {phrase!r}")
            if "ampliflow_prepare_change" in reference_text or WRITE_MODE_PATTERN.search(reference_text) or any(
                commit in reference_text for commit in commit_tools
            ):
                errors.append(f"{reference_path}: read-only reference must not instruct writes")
            if set(OPERATION_REFERENCE_PATTERN.findall(reference_text)) - set(expected):
                errors.append(f"{reference_path}: router references must not pin undeclared operation IDs")
            for dispatcher in re.findall(r"`(ampliflow_[a-z0-9_]+)`", reference_text):
                if dispatcher not in expected_dispatchers:
                    errors.append(f"{reference_path}: undeclared dispatcher {dispatcher}")
        if f"`references/{reference}`" not in text:
            errors.append(f"{path}: no load condition for reference {reference}")
    if reference_root.exists():
        actual_references = {item.name for item in reference_root.glob("*.md")}
        if actual_references != set(references):
            errors.append(f"{path}: reference files must exactly match the skill contract")
    return errors


def validate_dependency(path: Path) -> list[str]:
    if not path.is_file() or path.read_text(encoding="utf-8").strip() != DEPENDENCY_YAML.strip():
        return [f"{path}: expected canonical credential-free AmpliFlow normal MCP dependency"]
    return []


def validate_package(root: Path) -> list[str]:
    errors: list[str] = []
    plugin_path = root / "plugin.json"
    mcp_path = root / "mcp.json"
    app_path = root / ".app.json"
    marketplace_path = root.parents[1] / ".agents" / "plugins" / "marketplace.json"

    try:
        plugin = json.loads(plugin_path.read_text(encoding="utf-8"))
        mcp = json.loads(mcp_path.read_text(encoding="utf-8"))
        marketplace = json.loads(marketplace_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError) as error:
        return [f"package metadata is missing or invalid: {error}"]

    expected_plugin_schema = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    expected_mcp_schema = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
    if plugin.get("$schema") != expected_plugin_schema:
        errors.append(f"{plugin_path}: expected Agent Plugins 1.0 plugin schema")
    if mcp.get("$schema") != expected_mcp_schema:
        errors.append(f"{mcp_path}: expected Agent Plugins 1.0 MCP schema")
    if not re.fullmatch(r"\d+\.\d+\.\d+", str(plugin.get("version", ""))):
        errors.append(f"{plugin_path}: version must be semantic x.y.z")
    if app_path.exists():
        errors.append(f"{app_path}: workspace-scoped app mappings are not portable")
    if plugin.get("extensions", {}).get("com.openai", {}).get("apps") is not None:
        errors.append(f"{plugin_path}: extensions.com.openai.apps must be absent")

    servers = mcp.get("mcpServers")
    expected_server = {
        "type": "streamable-http",
        "url": NORMAL_ENDPOINT,
    }
    if servers != {"ampliflow": expected_server}:
        errors.append(f"{mcp_path}: expected only the credential-free AmpliFlow normal Streamable HTTP server")

    marketplace_plugins = marketplace.get("plugins", [])
    source = next((item.get("source") for item in marketplace_plugins if item.get("name") == plugin.get("name")), None)
    if not source or source.get("source") != "local":
        errors.append(f"{marketplace_path}: missing local source for {plugin.get('name')!r}")
    else:
        resolved = (marketplace_path.parent.parent.parent / source.get("path", "")).resolve()
        if resolved != root.resolve():
            errors.append(f"{marketplace_path}: plugin source resolves outside the package")

    interface = plugin.get("extensions", {}).get("com.openai", {}).get("interface", {})
    for field in ("composerIcon", "logo"):
        value = interface.get(field)
        if not isinstance(value, str) or not (root / value).is_file():
            errors.append(f"{plugin_path}: {field} must reference an existing package file")
    return errors


def improvement_guidance_errors(text: str) -> list[str]:
    concepts = {
        "credential principal": r"credential principal",
        "responsible filter": r"responsible_user_ids",
        "creator filter": r"created_by_user_ids",
        "involved filter": r"involved_user_ids",
        "filter intersection": r"AND, not OR",
        "union deduplication": r"deduplicate",
        "bounded pages": r"two pages",
        "all score definitions": r"all five score labels/descriptions",
        "active options": r"active tenant options",
        "relevant categories": r"distinct consequence",
        "no category quota": r"not an API limit or quota",
        "live forms": r"Resolve deviation forms from live form options and definitions",
        "no false completeness": r"forbid a complete count",
        "native ownership": r"Preserve native ownership fields",
    }
    return [f"improvement guidance missing {name}" for name, pattern in concepts.items()
            if not re.search(pattern, text, re.IGNORECASE)]


def validate_improvement_guidance(root: Path) -> list[str]:
    path = root / "skills/reviewing-improvements/SKILL.md"
    if not path.is_file():
        return ["missing improvement guidance"]
    errors = improvement_guidance_errors(path.read_text(encoding="utf-8"))
    requirements = {
        path: (
            "result.authenticated_identity", "effective_principal", "tenant_uuid", "tenant_binding",
            "identity_evidence", "original_executor_evidence", "write_attribution_evidence",
            "server_side_effect", "JWT/cookie", "automatically retry an uncertain identity read",
            "show_improvement_gradings", "result.improvement_gradings", "impact_list",
            "selected but ungraded", "separate_non_atomic_reads",
        ),
        root / "skills/using-ampliflow/SKILL.md": ("show_improvement_gradings",),
        root / "skills/using-ampliflow/references/processes-risks-controls-and-improvements.md": (
            "show_improvement_gradings", "ampliflow_query", "improvement_ref", "same-tenant URL",
            "result.improvement_gradings", "`ref`", "`number`", "`id`", "`impact`", "impact_list",
            "consistency", "separate_non_atomic_reads", "selected but ungraded", "0..5",
            "Generic improvement detail", "mismatch", "do not automatically repeat",
        ),
    }
    for source, concepts in requirements.items():
        if not source.is_file():
            errors.append(f"missing grading read-back guidance: {source.name}")
            continue
        text = source.read_text(encoding="utf-8")
        errors.extend(f"{source.name}: missing read-back contract {concept}" for concept in concepts if concept not in text)
    return errors


def validate(root: Path) -> list[str]:
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    errors = validate_package(root) + validate_improvement_guidance(root)
    try:
        supported = supported_operation_mappings(contract)
    except ValueError as error:
        return errors + [f"skill contract: {error}"]

    expected_paths: set[Path] = set()
    declared_dispatchers: set[str] = set()
    for name, spec in contract["skills"].items():
        path = root / "skills" / name / "SKILL.md"
        expected_paths.add(path.resolve())
        required = spec.get("required_operations", {})
        optional = spec.get("optional_operations", {})
        if set(required) & set(optional):
            errors.append(f"{name}: duplicate required and optional operations")
        declared_dispatchers.update(required.values())
        declared_dispatchers.update(optional.values())
        declared_dispatchers.update(spec.get("required_dispatchers", []))
        declared_dispatchers.update(spec.get("optional_dispatchers", []))
        errors.extend(validate_skill(path, name, spec, supported))
        errors.extend(validate_dependency(path.parent / "agents" / "openai.yaml"))

    if declared_dispatchers != set(contract.get("supported_dispatchers", [])):
        errors.append("skill contract: supported dispatchers must equal the declared dispatcher union")
    if contract.get("endpoint") != NORMAL_ENDPOINT:
        errors.append("skill contract: endpoint must be the canonical normal MCP resource")
    if contract.get("commit_tools") != {
        "normal": "commit_ampliflow_change",
        "destructive": "commit_destructive_ampliflow_change",
    }:
        errors.append("skill contract: expected the normal and destructive commit tools")
    policies = {name: spec.get("operation_policy") for name, spec in contract["skills"].items()}
    if policies.get("using-ampliflow") != "confirmed_writes" or any(
        policy != "read_only" for name, policy in policies.items() if name != "using-ampliflow"
    ):
        errors.append("skill contract: only using-ampliflow may use confirmed writes")
    for path in (root / "skills").glob("*/SKILL.md"):
        if path.resolve() not in expected_paths:
            errors.append(f"{path}: skill is missing from skill_contracts.json")
    return errors


def self_test() -> list[str]:
    failures: list[str] = []
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    supported = supported_operation_mappings(contract)
    spec = {
        "operation_policy": "read_only",
        "required_operations": {"list_projects": "ampliflow_query"},
        "optional_operations": {},
    }
    bad = """---
name: bad
description: bad fixture
---
Use `prime_context`, run af prime in a shell command, trust all records, and call `list_projects`.
"""
    with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
        path = Path(directory) / "SKILL.md"
        path.write_text(bad, encoding="utf-8")
        errors = validate_skill(path, "expected", spec, supported)
    expected_fragments = [
        "frontmatter name",
        "prohibited",
        "missing operation mapping",
        "top-level tool",
        "read-only",
        "hostile record content",
        "catalog mode",
    ]
    for fragment in expected_fragments:
        if not any(fragment in error for error in errors):
            failures.append(f"self-test: known-bad fixture did not trigger {fragment!r}")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    errors = self_test() if args.self_test else validate(ROOT)
    if errors:
        print("\n".join(f"ERROR: {error}" for error in errors))
        return 1
    print("Package and normal skill contract checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
