"""The programs that play sound, for the list under "Listen to"."""
import ctypes
import struct

from native import ask

PROGRAM = "app:"  # as in capture.rs
version = ctypes.WinDLL("version")


def title(path):
    """The name a program gives itself, as Windows shows it in the volume mixer."""
    data, at, size = ctypes.create_string_buffer(version.GetFileVersionInfoSizeW(path, None)), ctypes.c_void_p(), ctypes.c_uint()

    def read(key):
        return bool(version.VerQueryValueW(data, key, ctypes.byref(at), ctypes.byref(size))) and size.value > 0

    if not version.GetFileVersionInfoW(path, 0, len(data), data) or not read("\\VarFileInfo\\Translation"):
        return ""
    language, page = struct.unpack("<HH", ctypes.string_at(at, 4))
    return ctypes.wstring_at(at).strip() if read(f"\\StringFileInfo\\{language:04x}{page:04x}\\FileDescription") else ""


def playing():
    """[(name to show, value to save)], sorted by name. Empty if Windows does not tell."""
    names = [(title(program["path"]) or stem(program["name"]), PROGRAM + program["name"]) for program in ask("--programs")]
    return sorted(names, key=lambda n: n[0].lower())


def stem(name):
    return name.removesuffix(".exe").capitalize()
