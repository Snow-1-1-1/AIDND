"""Count spoken words with the Windows ICU word-break dictionary."""
import ctypes
from functools import lru_cache


@lru_cache(maxsize=1)
def _icu():
    lib=ctypes.CDLL("icu.dll",winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
    pointer=ctypes.c_void_p
    integer=ctypes.c_int32
    lib.ubrk_open.argtypes=[integer,ctypes.c_char_p,pointer,integer,ctypes.POINTER(integer)]
    lib.ubrk_open.restype=pointer
    lib.ubrk_next.argtypes=[pointer]
    lib.ubrk_getRuleStatus.argtypes=[pointer]
    lib.ubrk_close.argtypes=[pointer]
    lib.ubrk_close.restype=None
    return lib


def count(text):
    lib=_icu()
    data=text.encode("utf-16-le")
    status=ctypes.c_int32()
    iterator=lib.ubrk_open(1,b"zh_CN",data,len(data)//2,ctypes.byref(status))
    if not iterator or status.value>0:
        raise ValueError("口信分词暂不可用。")
    try:
        words=0
        while lib.ubrk_next(iterator)!=-1:
            if lib.ubrk_getRuleStatus(iterator)>=100:words+=1
        return words
    finally:
        lib.ubrk_close(iterator)
