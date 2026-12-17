from modules.reverse_engineering.binary import file_sha256, inspect_binary, resolve_binary


def test_inspect_elf_binary():
    info = inspect_binary("/bin/true")
    assert info.format == "elf"
    assert info.bits in (32, 64)
    assert info.sha256 and len(info.sha256) == 64
    assert info.format == "elf"


def test_inspect_script(tmp_path):
    script = tmp_path / "tool.sh"
    script.write_text("#!/bin/sh\necho hi\n")
    info = inspect_binary(str(script))
    assert info.format == "script"
    assert info.notes


def test_inspect_unknown_data(tmp_path):
    data = tmp_path / "blob.bin"
    data.write_bytes(b"\x00\x01\x02\x03" * 16)
    info = inspect_binary(str(data))
    assert info.format == "data"


def test_hash_matches_reference(tmp_path):
    import hashlib

    path = tmp_path / "file.bin"
    path.write_bytes(b"hexstrike")
    assert file_sha256(path) == hashlib.sha256(b"hexstrike").hexdigest()


def test_missing_binary_raises(tmp_path):
    import pytest

    from core.exceptions import ValidationError

    with pytest.raises(ValidationError):
        resolve_binary(str(tmp_path / "missing"))
