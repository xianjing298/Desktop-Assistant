# -*- coding: utf-8 -*-
"""WinHTTP 封装：只用系统 DLL，不依赖 ssl/urllib（裁剪运行时里没有）。

用途仅限「检查更新」：GET GitHub 的 releases/latest JSON，再把安装包
流式下载到本地。所有请求都走 HTTPS，并跟随系统代理设置。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes as wt

_winhttp = ctypes.WinDLL("winhttp", use_last_error=True)

WINHTTP_ACCESS_TYPE_DEFAULT_PROXY = 0
WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY = 4
WINHTTP_FLAG_SECURE = 0x00800000
WINHTTP_QUERY_STATUS_CODE = 19
WINHTTP_QUERY_FLAG_NUMBER = 0x20000000
ERROR_INSUFFICIENT_BUFFER = 122

HINTERNET = ctypes.c_void_p
INTERNET_PORT = ctypes.c_ushort

WinHttpOpen = _winhttp.WinHttpOpen
WinHttpOpen.argtypes = (wt.LPCWSTR, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD)
WinHttpOpen.restype = HINTERNET

WinHttpConnect = _winhttp.WinHttpConnect
WinHttpConnect.argtypes = (HINTERNET, wt.LPCWSTR, INTERNET_PORT, wt.DWORD)
WinHttpConnect.restype = HINTERNET

WinHttpOpenRequest = _winhttp.WinHttpOpenRequest
WinHttpOpenRequest.argtypes = (
    HINTERNET, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR,
    ctypes.POINTER(wt.LPCWSTR), wt.DWORD,
)
WinHttpOpenRequest.restype = HINTERNET

WinHttpSendRequest = _winhttp.WinHttpSendRequest
WinHttpSendRequest.argtypes = (
    HINTERNET, wt.LPCWSTR, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_size_t,
)
WinHttpSendRequest.restype = wt.BOOL

WinHttpReceiveResponse = _winhttp.WinHttpReceiveResponse
WinHttpReceiveResponse.argtypes = (HINTERNET, ctypes.c_void_p)
WinHttpReceiveResponse.restype = wt.BOOL

WinHttpQueryHeaders = _winhttp.WinHttpQueryHeaders
WinHttpQueryHeaders.argtypes = (
    HINTERNET, wt.DWORD, wt.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(wt.DWORD),
    ctypes.POINTER(wt.DWORD),
)
WinHttpQueryHeaders.restype = wt.BOOL

WinHttpQueryDataAvailable = _winhttp.WinHttpQueryDataAvailable
WinHttpQueryDataAvailable.argtypes = (HINTERNET, ctypes.POINTER(wt.DWORD))
WinHttpQueryDataAvailable.restype = wt.BOOL

WinHttpReadData = _winhttp.WinHttpReadData
WinHttpReadData.argtypes = (HINTERNET, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD))
WinHttpReadData.restype = wt.BOOL

WinHttpSetTimeouts = _winhttp.WinHttpSetTimeouts
WinHttpSetTimeouts.argtypes = (HINTERNET, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int)
WinHttpSetTimeouts.restype = wt.BOOL

WinHttpCloseHandle = _winhttp.WinHttpCloseHandle
WinHttpCloseHandle.argtypes = (HINTERNET,)
WinHttpCloseHandle.restype = wt.BOOL

USER_AGENT = "XianJingDeskAssistant/1.0"


class HttpError(Exception):
    """网络请求失败（连不上、状态码非 200、超时）。"""


def split_url(url: str) -> tuple[str, str, str, int]:
    """把 https URL 拆成 (scheme, host, path_with_query, port)，不依赖 urllib。"""
    text = str(url).strip()
    scheme, sep, rest = text.partition("://")
    if not sep or scheme.lower() not in ("http", "https"):
        raise HttpError(f"不支持的 URL: {url}")
    host, _, path = rest.partition("/")
    path = "/" + path
    port = 443 if scheme.lower() == "https" else 80
    if ":" in host:
        host, _, port_text = host.partition(":")
        try:
            port = int(port_text)
        except ValueError:
            raise HttpError(f"端口不合法: {url}") from None
    return scheme.lower(), host, path, port


def _open_session():
    """建立 WinHTTP 会话，优先用系统代理自动配置。"""
    session = WinHttpOpen(
        USER_AGENT, WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, None, None, 0,
    )
    if not session:
        session = WinHttpOpen(
            USER_AGENT, WINHTTP_ACCESS_TYPE_DEFAULT_PROXY, None, None, 0,
        )
    if not session:
        raise HttpError("WinHttpOpen 失败")
    WinHttpSetTimeouts(session, 15000, 15000, 30000, 60000)
    return session


def _request(session, host: str, path: str, port: int, secure: bool):
    """发起 GET 并拿到响应头（返回 request 句柄，状态码通过 _status_code 取）。"""
    connect = WinHttpConnect(session, host, port, 0)
    if not connect:
        raise HttpError(f"无法连接 {host}")
    flags = WINHTTP_FLAG_SECURE if secure else 0
    request = WinHttpOpenRequest(connect, "GET", path, None, None, None, flags)
    if not request:
        WinHttpCloseHandle(connect)
        raise HttpError(f"无法创建请求 {host}")
    try:
        if not WinHttpSendRequest(request, None, -1, None, 0, 0, 0):
            raise HttpError(f"发送请求失败 {host}")
        if not WinHttpReceiveResponse(request, None):
            raise HttpError(f"没有收到响应 {host}")
        return request, connect
    except HttpError:
        WinHttpCloseHandle(request)
        WinHttpCloseHandle(connect)
        raise


def _status_code(request) -> int:
    """读取 HTTP 状态码，读不到按 0 处理。"""
    value = wt.DWORD(0)
    size = wt.DWORD(ctypes.sizeof(value))
    ok = WinHttpQueryHeaders(
        request, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
        None, ctypes.byref(value), ctypes.byref(size), None,
    )
    return int(value.value) if ok else 0


def _read_all(request, sink=None, progress=None) -> int:
    """循环读响应体；sink 为 None 时丢弃，返回总字节数。"""
    total = 0
    buffer = ctypes.create_string_buffer(64 * 1024)
    while True:
        available = wt.DWORD(0)
        if not WinHttpQueryDataAvailable(request, ctypes.byref(available)):
            raise HttpError("读取响应失败")
        if available.value == 0:
            break
        read = wt.DWORD(0)
        chunk = min(int(available.value), 64 * 1024)
        if not WinHttpReadData(request, buffer, chunk, ctypes.byref(read)):
            raise HttpError("读取响应失败")
        if read.value == 0:
            break
        data = buffer.raw[:read.value]
        total += read.value
        if sink is not None:
            sink(data)
        if progress is not None:
            progress(total)
    return total


def get_text(url: str, limit: int = 2 * 1024 * 1024) -> str:
    """GET 一个 URL 并返回 UTF-8 文本；非 200 抛 HttpError。"""
    scheme, host, path, port = split_url(url)
    session = _open_session()
    connect = None
    request = None
    try:
        request, connect = _request(session, host, path, port, scheme == "https")
        status = _status_code(request)
        if status != 200:
            raise HttpError(f"HTTP {status}")
        chunks: list[bytes] = []
        total = _read_all(request, sink=chunks.append)
        if total > limit:
            raise HttpError("响应体过大")
        return b"".join(chunks).decode("utf-8", "replace")
    finally:
        if request:
            WinHttpCloseHandle(request)
        if connect:
            WinHttpCloseHandle(connect)
        WinHttpCloseHandle(session)


def download_to(url: str, dest, progress=None) -> int:
    """把 URL 内容流式写入 dest（Path 或字符串），返回写入字节数。

    progress(已下载字节) 每次读取回调一次，用于界面显示进度。
    """
    scheme, host, path, port = split_url(url)
    session = _open_session()
    connect = None
    request = None
    try:
        request, connect = _request(session, host, path, port, scheme == "https")
        status = _status_code(request)
        if status != 200:
            raise HttpError(f"HTTP {status}")
        written = 0
        with open(dest, "wb") as handle:
            def _write(data: bytes) -> None:
                handle.write(data)

            written = _read_all(request, sink=_write, progress=progress)
        return written
    finally:
        if request:
            WinHttpCloseHandle(request)
        if connect:
            WinHttpCloseHandle(connect)
        WinHttpCloseHandle(session)


def available() -> bool:
    """当前平台是否能使用 WinHTTP（仅 Windows）。"""
    try:
        session = _open_session()
    except (OSError, HttpError):
        return False
    WinHttpCloseHandle(session)
    return True


__all__ = ["HttpError", "get_text", "download_to", "split_url", "available"]
