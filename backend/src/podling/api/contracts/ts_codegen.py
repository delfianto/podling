"""Generate Oxfmt/Oxlint-compliant TypeScript contracts from OpenAPI 3.1.0 JSON Schema."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any


def _ref_name(ref: str) -> str:
    return ref.rsplit("/", 1)[-1]


def _schema_to_ts(schema: Mapping[str, Any]) -> str:
    if "$ref" in schema:
        return _ref_name(str(schema["$ref"]))
    if "const" in schema:
        return json.dumps(schema["const"])
    if "enum" in schema:
        return " | ".join(json.dumps(item) for item in schema["enum"])
    if "anyOf" in schema:
        parts: list[str] = []
        for variant in schema["anyOf"]:
            rendered = _schema_to_ts(variant)
            if rendered not in parts:
                parts.append(rendered)
        return " | ".join(parts)
    if "oneOf" in schema:
        parts = []
        for variant in schema["oneOf"]:
            rendered = _schema_to_ts(variant)
            if rendered not in parts:
                parts.append(rendered)
        return " | ".join(parts)

    schema_type = schema.get("type")
    if schema_type == "null":
        return "null"
    if schema_type == "string":
        return "string"
    if schema_type in {"integer", "number"}:
        return "number"
    if schema_type == "boolean":
        return "boolean"
    if schema_type == "array":
        items = schema.get("items")
        inner = _schema_to_ts(items) if isinstance(items, Mapping) else "unknown"
        return f"Array<{inner}>"
    if schema_type == "object":
        additional = schema.get("additionalProperties")
        if isinstance(additional, Mapping):
            val_ts = _schema_to_ts(additional)
            return f"Record<string, {val_ts}>"
        props = schema.get("properties")
        if isinstance(props, Mapping):
            required = set(schema.get("required") or ())
            lines = [
                f"  {key}{'' if key in required else '?'}: {_schema_to_ts(val)};"
                for key, val in props.items()
            ]
            return "{\n" + "\n".join(lines) + "\n}"
        return "Record<string, unknown>"
    return "unknown"


def render_typescript_contracts(openapi_spec: Mapping[str, Any]) -> str:
    """Render ``components.schemas`` and ``PodlingOwnedOperations`` as TypeScript."""
    chunks: list[str] = [
        "// AUTO-GENERATED FROM contracts/openapi.yaml — DO NOT EDIT MANUALLY.",
        "// Regenerate with: just contracts",
        "",
    ]

    schemas: Mapping[str, Any] = openapi_spec["components"]["schemas"]
    for name in sorted(schemas):
        schema = schemas[name]
        props = schema.get("properties") if isinstance(schema, Mapping) else None
        if isinstance(props, Mapping):
            required = set(schema.get("required") or ())
            chunks.append(f"export interface {name} {{")
            for prop_name, prop_schema in props.items():
                opt = "" if prop_name in required else "?"
                ts_type = _schema_to_ts(prop_schema)
                chunks.append(f"  {prop_name}{opt}: {ts_type};")
            if schema.get("additionalProperties") is True:
                chunks.append("  [key: string]: unknown;")
            chunks.append("}")
        else:
            chunks.append(f"export type {name} = {_schema_to_ts(schema)};")
        chunks.append("")

    chunks.append("export interface PodlingOwnedOperations {")
    paths: Mapping[str, Any] = openapi_spec["paths"]
    for path, methods in paths.items():
        for method, op in methods.items():
            op_id = op["operationId"]
            req_schema = (
                op.get("requestBody", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema")
            )
            success_code = "202" if "202" in op["responses"] else "200"
            content_map = op["responses"][success_code]["content"]
            media = content_map.get("application/json") or content_map.get(
                "text/event-stream"
            )
            res_schema = media["schema"]
            chunks.append(f"  {op_id}: {{")
            chunks.append(f'    method: "{method.upper()}";')
            chunks.append(f'    path: "{path}";')
            if isinstance(req_schema, Mapping):
                chunks.append(f"    requestBody: {_schema_to_ts(req_schema)};")
            chunks.append(f"    response: {_schema_to_ts(res_schema)};")
            chunks.append("  };")
    chunks.append("}")
    chunks.append("")
    return "\n".join(chunks)
