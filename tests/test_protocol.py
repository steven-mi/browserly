import io
import json
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))
sys.path.insert(0, str(ROOT / "scripts"))

from browserly.host import protocol  # noqa: E402
import gen_schema  # noqa: E402


def req(**over):
    base = {"protocolVersion": "1.0", "id": "r1", "command": "tabs.list", "target": {}, "args": {}}
    base.update(over)
    return base


def test_native_framing_roundtrip():
    buf = io.BytesIO()
    protocol.write_native_message(buf, {"a": "ü", "b": [1, 2]})
    buf.seek(0)
    assert protocol.read_native_message(buf) == {"a": "ü", "b": [1, 2]}
    assert protocol.read_native_message(buf) is None  # clean EOF


def test_native_framing_truncated_body_is_eof():
    buf = io.BytesIO(struct.pack("=I", 50) + b"{}")
    assert protocol.read_native_message(buf) is None


def test_request_to_chrome_over_1mib_rejected():
    with pytest.raises(protocol.ProtocolError) as e:
        protocol.write_native_message(io.BytesIO(), {"x": "a" * (1024 * 1024)})
    assert e.value.code == "MESSAGE_TOO_LARGE"


def test_valid_request_normalised():
    out = protocol.validate_request(req(target=None, args=None))
    assert out == {"id": "r1", "command": "tabs.list", "target": {}, "args": {}}


@pytest.mark.parametrize(
    "bad, code",
    [
        ("nope", "PROTOCOL_ERROR"),
        (req(id=""), "PROTOCOL_ERROR"),
        (req(id=5), "PROTOCOL_ERROR"),
        (req(id="x" * 200), "PROTOCOL_ERROR"),
        (req(protocolVersion="2.0"), "PROTOCOL_ERROR"),
        (req(protocolVersion=None), "PROTOCOL_ERROR"),
        (req(command="rm -rf"), "UNKNOWN_COMMAND"),
        (req(command=None), "UNKNOWN_COMMAND"),
        (req(target={"tabId": "7"}), "PROTOCOL_ERROR"),
        (req(target={"tabId": True}), "PROTOCOL_ERROR"),
        (req(target=[]), "PROTOCOL_ERROR"),
        (req(args=[1]), "PROTOCOL_ERROR"),
    ],
)
def test_invalid_requests(bad, code):
    with pytest.raises(protocol.ProtocolError) as e:
        protocol.validate_request(bad)
    assert e.value.code == code


def test_minor_version_is_accepted():
    protocol.validate_request(req(protocolVersion="1.7"))


def test_schema_file_is_in_sync_with_protocol():
    on_disk = json.loads((ROOT / "protocol" / "schema.json").read_text())
    assert on_disk == gen_schema.build(), "run scripts/gen_schema.py"
    assert set(on_disk["$defs"]["request"]["properties"]["command"]["enum"]) == protocol.ALL_COMMANDS


def test_every_extension_command_has_a_handler_in_router_js():
    """Guards against the allowlist and the extension drifting apart."""
    js = (ROOT / "extension" / "router.js").read_text()
    import re

    handled = set(re.findall(r'H\["([\w.]+)"\]', js))
    block = re.search(r"const PAGE_COMMANDS = \[(.*?)\];", js, re.S).group(1)
    handled |= set(re.findall(r'"([\w.]+)"', block))
    assert protocol.EXTENSION_COMMANDS == handled
