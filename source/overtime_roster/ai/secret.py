"""One secret of the player's, the key of a picture service, in Windows' Credential Manager. Never in a file, log, draft or page."""
import ctypes
import os
from ctypes import wintypes as W

TARGET = 'OvertimeNHL24/PictureAI'
GENERIC, LOCAL_MACHINE = 1, 2
LONGEST = 1024


class _Credential(ctypes.Structure):
    _fields_ = [('Flags', W.DWORD), ('Type', W.DWORD), ('TargetName', W.LPWSTR), ('Comment', W.LPWSTR), ('LastWritten', W.FILETIME),
                ('BlobSize', W.DWORD), ('Blob', ctypes.c_void_p), ('Persist', W.DWORD), ('AttributeCount', W.DWORD),
                ('Attributes', ctypes.c_void_p), ('TargetAlias', W.LPWSTR), ('UserName', W.LPWSTR)]


def _api():
    if os.name != 'nt':
        raise OSError('Windows only')
    api = ctypes.WinDLL('advapi32', use_last_error=True)
    api.CredWriteW.argtypes = (ctypes.POINTER(_Credential), W.DWORD)
    api.CredReadW.argtypes = (W.LPCWSTR, W.DWORD, W.DWORD, ctypes.POINTER(ctypes.POINTER(_Credential)))
    api.CredDeleteW.argtypes = (W.LPCWSTR, W.DWORD, W.DWORD)
    api.CredFree.argtypes = (ctypes.c_void_p,)
    return api


def save(key, target=TARGET):
    raw = ctypes.create_string_buffer(key.encode('utf-8'))
    c = _Credential(Type=GENERIC, TargetName=target, BlobSize=len(raw) - 1, Blob=ctypes.cast(raw, ctypes.c_void_p), Persist=LOCAL_MACHINE,
                    UserName='Overtime NHL 24')
    if not _api().CredWriteW(ctypes.byref(c), 0):
        raise ctypes.WinError(ctypes.get_last_error())


def load(target=TARGET):
    """The key, or '' when there is none."""
    try:
        api = _api()
    except OSError:
        return ''
    found = ctypes.POINTER(_Credential)()
    if not api.CredReadW(target, GENERIC, 0, ctypes.byref(found)):
        return ''
    try:
        return ctypes.string_at(found.contents.Blob, found.contents.BlobSize).decode('utf-8', 'replace')
    finally:
        api.CredFree(found)


def forget(target=TARGET):
    if os.name == 'nt':
        _api().CredDeleteW(target, GENERIC, 0)
