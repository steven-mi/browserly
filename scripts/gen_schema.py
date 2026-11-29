#!/usr/bin/env python3
"""Regenerate protocol/schema.json from native-host/protocol.py (the command list is the source of truth)."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "native-host"))
import protocol  # noqa: E402


def build() -> dict:
    commands = sorted(protocol.ALL_COMMANDS)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://humanbrowser.dev/schema/1.0/protocol.json",
        "title": "HumanBrowser protocol",
        "description": (
            "Messages between an SDK and the native host (newline-delimited JSON over a Unix socket). "
            "The host forwards requests to the extension and returns responses with the original id."
        ),
        "$defs": {
            "version": {"type": "string", "pattern": r"^1\.\d+$"},
            "request": {
                "type": "object",
                "required": ["protocolVersion", "id", "command"],
                "additionalProperties": False,
                "properties": {
                    "protocolVersion": {"$ref": "#/$defs/version"},
                    "id": {"type": "string", "minLength": 1, "maxLength": protocol.MAX_ID_LENGTH},
                    "command": {"enum": commands},
                    "target": {
                        "type": "object",
                        "properties": {"tabId": {"type": "integer"}},
                        "additionalProperties": False,
                    },
                    "args": {"type": "object"},
                },
            },
            "response": {
                "type": "object",
                "required": ["protocolVersion", "id", "success"],
                "properties": {
                    "protocolVersion": {"$ref": "#/$defs/version"},
                    "id": {"type": ["string", "null"]},
                    "success": {"type": "boolean"},
                    "result": {},
                    "error": {"$ref": "#/$defs/error"},
                },
                "oneOf": [
                    {"properties": {"success": {"const": True}}, "required": ["result"]},
                    {"properties": {"success": {"const": False}}, "required": ["error"]},
                ],
            },
            "error": {
                "type": "object",
                "required": ["code", "message"],
                "properties": {
                    "code": {
                        "enum": [
                            "BROWSER_UNAVAILABLE", "TAB_NOT_FOUND", "NAVIGATION_ERROR", "NAVIGATED",
                            "ELEMENT_NOT_FOUND", "ELEMENT_NOT_VISIBLE", "TIMEOUT", "PERMISSION_DENIED",
                            "PROTOCOL_ERROR", "UNKNOWN_COMMAND", "MESSAGE_TOO_LARGE", "TOO_MANY_REQUESTS",
                            "INVALID_ARGUMENT", "INVALID_SELECTOR", "INVALID_ELEMENT", "EXECUTION_ERROR",
                        ]
                    },
                    "message": {"type": "string"},
                },
            },
            "event": {
                "type": "object",
                "required": ["protocolVersion", "event"],
                "properties": {
                    "protocolVersion": {"$ref": "#/$defs/version"},
                    "event": {"enum": ["navigation", "tab_created", "tab_closed", "content_changed", "scroll"]},
                    "tabId": {"type": "integer"},
                    "data": {"type": "object"},
                },
            },
        },
        "oneOf": [
            {"$ref": "#/$defs/request"},
            {"$ref": "#/$defs/response"},
            {"$ref": "#/$defs/event"},
        ],
    }


if __name__ == "__main__":
    out = ROOT / "protocol" / "schema.json"
    out.write_text(json.dumps(build(), indent=2) + "\n")
    print(f"wrote {out}")
