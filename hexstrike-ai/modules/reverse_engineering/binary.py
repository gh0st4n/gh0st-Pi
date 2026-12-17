"""Portable binary metadata and ELF protection inspection (no external tools)."""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.exceptions import ValidationError

_ELF_MACHINES = {
    0x03: "x86", 0x3E: "x86-64", 0x28: "ARM", 0xB7: "AArch64",
    0x08: "MIPS", 0x14: "PowerPC", 0x2A: "SuperH", 0xF3: "RISC-V",
}
_PE_MACHINES = {
    0x014C: "x86", 0x8664: "x86-64", 0xAA64: "AArch64", 0x01C4: "ARMv7",
}
_MACHO_MAGIC = {b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"}


@dataclass
class BinaryInfo:
    path: str
    size: int = 0
    sha256: str = ""
    format: str = "unknown"
    arch: Optional[str] = None
    bits: Optional[int] = None
    endian: Optional[str] = None
    entry: Optional[str] = None
    is_dynamic: Optional[bool] = None
    sections: int = 0
    protections: Dict[str, Any] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "size": self.size,
            "sha256": self.sha256,
            "format": self.format,
            "arch": self.arch,
            "bits": self.bits,
            "endian": self.endian,
            "entry": self.entry,
            "is_dynamic": self.is_dynamic,
            "sections": self.sections,
            "protections": self.protections,
            "notes": self.notes,
        }


def resolve_binary(path: str) -> Path:
    candidate = Path(path).expanduser()
    candidate = candidate.resolve() if candidate.is_absolute() else (Path.cwd() / candidate).resolve()
    if not candidate.is_file():
        raise ValidationError(f"Binary not found: {path}")
    return candidate


def file_sha256(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def _parse_elf(data: bytes, info: BinaryInfo) -> None:
    is_64 = data[4] == 2
    little = data[5] == 1
    info.bits = 64 if is_64 else 32
    info.endian = "little" if little else "big"
    info.format = "elf"
    info.arch = "unknown"
    if is_64:
        header = struct.unpack_from("<HHIQQQIHHHHHH", data, 16)
        (e_type, e_machine, _, e_entry, e_phoff, _, _, _,
         e_phentsize, e_phnum, _, _, _) = header
        ph_format, ph_size = "<IIQQQQQQ", 56
    else:
        header = struct.unpack_from("<HHIIIIIHHHHHH", data, 16)
        (e_type, e_machine, _, e_entry, e_phoff, _, _, _,
         e_phentsize, e_phnum, _, _, _) = header
        ph_format, ph_size = "<IIIIIIII", 32
    if e_phentsize:
        ph_size = e_phentsize
    info.arch = _ELF_MACHINES.get(e_machine, f"machine-0x{e_machine:x}")
    info.entry = hex(e_entry)
    info.is_dynamic = e_type == 3
    if e_type == 3:
        info.protections["pie"] = True
    elif e_type == 2:
        info.protections["pie"] = False

    has_relro = False
    stack_flags: Optional[int] = None
    for index in range(e_phnum):
        offset = e_phoff + index * ph_size
        if offset + ph_size > len(data):
            info.notes.append("Program header table is truncated")
            break
        values = struct.unpack_from(ph_format, data, offset)
        if is_64:
            p_type, p_flags = values[0], values[1]
        else:
            p_type, p_flags = values[0], values[6]
        if p_type == 0x6474E552:  # PT_GNU_RELRO
            has_relro = True
        if p_type == 0x6474E551:  # PT_GNU_STACK
            stack_flags = p_flags
    if stack_flags is not None:
        info.protections["executable_stack"] = bool(stack_flags & 0x1)
        info.protections["nx"] = not bool(stack_flags & 0x1)
    if has_relro:
        info.protections["relro"] = True


def _parse_pe(data: bytes, info: BinaryInfo) -> None:
    info.format = "pe"
    info.endian = "little"
    if len(data) < 0x40:
        info.notes.append("PE header is truncated")
        return
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_offset + 24 > len(data) or data[pe_offset:pe_offset + 4] != b"PE\x00\x00":
        info.notes.append("Invalid PE signature")
        return
    machine, section_count = struct.unpack_from("<HH", data, pe_offset + 4)
    characteristics = struct.unpack_from("<H", data, pe_offset + 22)[0]
    info.arch = _PE_MACHINES.get(machine, f"machine-0x{machine:x}")
    info.bits = 64 if machine in (0x8664, 0xAA64) else 32
    info.sections = int(section_count)
    info.protections["dll"] = bool(characteristics & 0x2000)
    info.protections["large_address_aware"] = bool(characteristics & 0x0020)
    info.protections["aslr"] = bool(characteristics & 0x0040)
    info.protections["nx_compat"] = bool(characteristics & 0x0100)
    info.notes.append("PE section level mitigations need external tools")


def inspect_binary(path: str) -> BinaryInfo:
    binary_path = resolve_binary(path)
    with binary_path.open("rb") as handle:
        header = handle.read(4096)
    info = BinaryInfo(path=str(binary_path), size=binary_path.stat().st_size, sha256=file_sha256(binary_path))
    if header.startswith(b"\x7fELF"):
        data = binary_path.read_bytes()
        _parse_elf(data, info)
    elif header.startswith(b"MZ"):
        _parse_pe(binary_path.read_bytes(), info)
    elif header[:4] in _MACHO_MAGIC:
        info.format = "macho"
        info.endian = "little" if header[:4] in (b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe") else "big"
        info.note = "Mach-O analysis needs external tools"
        info.notes.append("Mach-O format detected; only metadata is available")
    elif header.startswith(b"#!"):
        info.format = "script"
        info.notes.append("File is an interpreter script, not a compiled binary")
    else:
        info.format = "data"
        info.notes.append("Unrecognized file format")
    return info
