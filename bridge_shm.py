"""Seqlock reads of the plugin shared-memory blocks. No Unreal import.

The plugin publishes each block with a seqlock (shared/BridgeShared.h): seq is odd
while a write is in progress and even when the snapshot is stable. A reader copies
the bytes only when the seq it saw before the copy is even and still the same after.
"""
import struct

try:
    import ctypes
    import ctypes.wintypes as wt
except Exception:  # pragma: no cover - non-Windows test of the pure helper
    ctypes = None
    wt = None


def seq_at(blob, offset=0):
    """Read a little-endian uint32. offset is into blob, which is already the bytes pull() returned."""
    return struct.unpack_from("<I", blob, offset)[0]


def consistent_copy(pull, size, seq_off=8, tries=4):
    """pull(offset, nbytes) -> bytes. One snapshot whose seqlock did not change, or None.

    pull may raise OSError if the view is gone. A seq that stays odd, or that changes
    across the copy, is a writer in progress: try again, then give up.
    """
    if size < seq_off + 4:
        return None
    for _ in range(tries):
        try:
            s0 = seq_at(pull(seq_off, 4))
        except (OSError, ValueError, TypeError):
            return None
        if s0 & 1:
            continue
        try:
            data = pull(0, size)
            s1 = seq_at(pull(seq_off, 4))
        except (OSError, ValueError, TypeError):
            return None
        if data is not None and len(data) == size and s0 == s1:
            return data
    return None


def prepare(k32):
    """Set wide-string and pointer argument types once. A W API given a narrow string misses the mapping."""
    if ctypes is None or getattr(prepare, "done", False):
        return
    k32.OpenFileMappingW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
    k32.OpenFileMappingW.restype = ctypes.c_void_p
    k32.MapViewOfFile.argtypes = [ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]
    k32.MapViewOfFile.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = wt.BOOL
    k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    k32.UnmapViewOfFile.restype = wt.BOOL
    prepare.done = True


def map_view(k32, name):
    """Map an existing named section. None if it is not there or the view fails.

    On success the open handle is kept for the life of the process. Closing it drops
    the mapping's name when the game exits, and a later Skyrim then creates a new
    section while this view still points at the old one. On failure the handle is closed
    so a retry does not leak one handle per attempt.
    """
    prepare(k32)
    h = k32.OpenFileMappingW(4, False, name)
    if not h:
        return None
    view = k32.MapViewOfFile(h, 4, 0, 0, 0)
    if not view:
        k32.CloseHandle(h)
        return None
    return view


def read_view(view, size, seq_off=8, tries=4):
    if not view:
        return None

    def pull(off, n, base=view):
        return ctypes.string_at(base + off, n)

    return consistent_copy(pull, size, seq_off, tries)


def self_test():
    buf = bytearray(32)
    struct.pack_into("<I", buf, 0, 0x42554B53)
    struct.pack_into("<I", buf, 8, 2)

    def pull(off, n, b=buf):
        return bytes(b[off:off + n])

    data = consistent_copy(pull, 32)
    assert data is not None and data[0:4] == struct.pack("<I", 0x42554B53)
    struct.pack_into("<I", buf, 8, 3)
    assert consistent_copy(pull, 32, tries=2) is None

    state = {"seq": 2}

    def pull_torn(off, n):
        blob = bytearray(32)
        struct.pack_into("<I", blob, 8, state["seq"])
        out = bytes(blob[off:off + n])
        if off == 0:
            state["seq"] = 4
        return out

    assert consistent_copy(pull_torn, 32, tries=1) is None
    assert consistent_copy(pull, 4, tries=1) is None
    return "ok"


if __name__ == "__main__":
    print(self_test())
