"""Volume of the Windows default output, read through Core Audio."""
import ctypes
from ctypes import POINTER, byref, c_float, c_int, c_long, c_ulong, c_void_p
import logging
from uuid import UUID

ENUMERATOR_CLASS = "BCDE0395-E52F-467C-8E3D-C4579291692E"
ENUMERATOR = "A95664D2-9614-4F35-A746-DE8DB63617E6"
ENDPOINT_VOLUME = "5CDF2C82-841E-4546-9722-0CF74078229A"
# Places in the method tables, from mmdeviceapi.h and endpointvolume.h.
RELEASE, ACTIVATE, DEFAULT_ENDPOINT, GET_VOLUME, GET_MUTE = 2, 3, 4, 9, 15
CLSCTX_ALL = 23
RENDER = CONSOLE = 0


def guid(text):
    return (ctypes.c_byte * 16).from_buffer_copy(UUID(text).bytes_le)


def call(obj, index, types=(), *args, result=ctypes.HRESULT):
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(result, c_void_p, *types)(table[index])(obj, *args)


def output_volume():
    """0 to 1, 0 when muted, None when Windows does not tell. For a thread that has COM, as the Qt main thread does."""
    enumerator, device, volume = c_void_p(), c_void_p(), c_void_p()
    level, mute = c_float(), c_int()
    try:
        create = ctypes.OleDLL("ole32").CoCreateInstance
        create(guid(ENUMERATOR_CLASS), None, CLSCTX_ALL, guid(ENUMERATOR), byref(enumerator))
        call(enumerator, DEFAULT_ENDPOINT, (c_int, c_int, c_void_p), RENDER, CONSOLE, byref(device))
        call(device, ACTIVATE, (c_void_p, c_ulong, c_void_p, c_void_p), guid(ENDPOINT_VOLUME), CLSCTX_ALL, None, byref(volume))
        call(volume, GET_VOLUME, (c_void_p,), byref(level))
        call(volume, GET_MUTE, (c_void_p,), byref(mute))
        return 0.0 if mute.value else level.value
    except OSError as exc:
        logging.warning("The Windows volume could not be read: %s", exc)
        return None
    finally:
        for obj in (volume, device, enumerator):
            if obj:
                call(obj, RELEASE, result=c_long)
