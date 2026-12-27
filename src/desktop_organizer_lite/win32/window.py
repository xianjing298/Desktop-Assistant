# -*- coding: utf-8 -*-
"""Win32 原生窗口基类与 WNDPROC 消息分发。"""

from __future__ import annotations

import ctypes
import traceback

from . import api as W
from . import types as T
from .layered import LayeredSurface

_WINDOW_REGISTRY: dict[int, "Win32Window"] = {}
_WNDPROC_REGISTRY: dict[str, T.WNDPROC] = {}


def _global_wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
    """全局窗口过程，按 HWND 分发到对应实例。"""
    window = _WINDOW_REGISTRY.get(hwnd)
    if window is None:
        return int(W.DefWindowProcW(T.HWND(hwnd), T.UINT(msg), T.WPARAM(wparam), T.LPARAM(lparam)))
    try:
        return int(window.on_message(msg, wparam, lparam))
    except Exception:
        # 业务异常不得终止消息循环。
        try:
            from ..config import get_log_path

            log_path = get_log_path()
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(f"[WNDPROC] msg={msg} wparam={wparam}\n{traceback.format_exc()}\n")
        except OSError:
            pass
        return int(W.DefWindowProcW(T.HWND(hwnd), T.UINT(msg), T.WPARAM(wparam), T.LPARAM(lparam)))


def _log_paint_failure() -> None:
    """把绘制异常堆栈追加到 app.log，便于定位自绘界面的问题。"""
    try:
        import traceback as _traceback

        from .. import config

        path = config.get_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write("PAINT FAIL: {}\n".format(_traceback.format_exc()))
    except OSError:
        pass


class Win32Window:
    """无子控件的轻量 Win32 窗口，子类通过 on_* 钩子处理消息。"""

    WNDCLASS_W = "DesktopOrganizerLiteWindow"
    # 不再带 WS_EX_TOPMOST：默认沉到普通窗口之下，由面板按交互动态调整 Z 序。
    EX_STYLE = T.WS_EX_TOOLWINDOW | T.WS_EX_NOACTIVATE | T.WS_EX_LAYERED
    STYLE = T.WS_POPUP | T.WS_VISIBLE
    # 类级默认值：部分测试直接 __new__ 构造实例，缺少 __init__ 时也要可读。
    surface: "LayeredSurface | None" = None

    def __init__(
        self,
        class_name: str,
        title: str,
        x: int,
        y: int,
        w: int,
        h: int,
        ex_style: int = EX_STYLE,
    ) -> None:
        """初始化窗口参数，尚未创建原生 HWND。"""
        self.class_name: str = class_name
        self.title: str = title
        self.x: int = int(x)
        self.y: int = int(y)
        self.w: int = int(w)
        self.h: int = int(h)
        self.ex_style: int = int(ex_style)
        self.hwnd: int = 0
        self.visible: bool = False
        self.dpi: int = 96
        self._destroyed: bool = False
        self._timers: set[int] = set()
        self._wndproc: T.WNDPROC = _global_wndproc
        self.surface: LayeredSurface | None = None
        self.register()

    def register(self) -> None:
        """注册 WNDCLASSW（保活 WNDPROC 回调避免 GC）。"""
        if self.class_name in _WNDPROC_REGISTRY:
            return
        callback = T.WNDPROC(_global_wndproc)
        _WNDPROC_REGISTRY[self.class_name] = callback
        wnd_class = T.WNDCLASSW()
        # CS_DBLCLKS 使系统投递 WM_LBUTTONDBLCLK，支持容器项双击打开。
        wnd_class.style = T.CS_DBLCLKS
        wnd_class.lpfnWndProc = callback
        wnd_class.cbClsExtra = 0
        wnd_class.cbWndExtra = 0
        wnd_class.hInstance = None
        wnd_class.hIcon = None
        # 注册类光标为标准箭头，杜绝沿用 Explorer 残留的忙光标。
        wnd_class.hCursor = W.load_arrow_cursor()
        wnd_class.hbrBackground = None
        wnd_class.lpszMenuName = None
        wnd_class.lpszClassName = self.class_name
        atom = W.RegisterClassW(ctypes.byref(wnd_class))
        if not atom and ctypes.get_last_error() != 1410:  # ERROR_CLASS_ALREADY_EXISTS
            raise OSError(f"RegisterClassW 失败，错误码 {ctypes.get_last_error()}")

    def create(self) -> None:
        """创建原生窗口并应用透明分层与圆角区域。"""
        hwnd = W.CreateWindowExW(
            T.DWORD(self.ex_style),
            self.class_name,
            self.title,
            T.DWORD(self.STYLE),
            self.x, self.y, self.w, self.h,
            None, None, None, None,
        )
        if not hwnd:
            raise OSError(f"CreateWindowExW 失败，错误码 {ctypes.get_last_error()}")
        self.hwnd = int(hwnd)
        _WINDOW_REGISTRY[self.hwnd] = self
        self.dpi = int(W.GetDpiForWindow(T.HWND(self.hwnd)) or 96)
        # 分层窗口不直接用 SetLayeredWindowAttributes，统一走 UpdateLayeredWindow 合成。
        if self.ex_style & T.WS_EX_LAYERED:
            self.surface = LayeredSurface()
        self.apply_round_region()
        self.visible = True

    def apply_round_region(self, radius_px: int = 8) -> None:
        """设置窗口圆角区域；SetWindowRgn 接管新区域所有权。"""
        if not self.hwnd:
            return
        scaled = round(radius_px * self.dpi / 96)
        region = W.CreateRoundRectRgn(0, 0, self.w + 1, self.h + 1, scaled * 2, scaled * 2)
        if region:
            W.SetWindowRgn(T.HWND(self.hwnd), T.HRGN(region), True)

    def show(self) -> None:
        """显示窗口（不抢焦点）。"""
        if self.hwnd:
            W.ShowWindow(T.HWND(self.hwnd), T.SW_SHOW)
            self.visible = True

    def hide(self) -> None:
        """隐藏窗口。"""
        if self.hwnd:
            W.ShowWindow(T.HWND(self.hwnd), T.SW_HIDE)
            self.visible = False

    def set_pos(self, x: int, y: int, w: int, h: int) -> None:
        """移动/调整窗口尺寸且不激活窗口。"""
        self.x, self.y, self.w, self.h = int(x), int(y), int(w), int(h)
        if self.hwnd:
            W.SetWindowPos(
                T.HWND(self.hwnd), None, self.x, self.y, self.w, self.h,
                T.SWP_NOZORDER | T.SWP_NOACTIVATE,
            )
            self.apply_round_region()
            self.invalidate()

    def paint_now(self, rect: tuple[int, int, int, int] | None = None) -> None:
        """立即把指定区域画进离屏画布并提交合成（分层窗口专用）。"""
        if not self.hwnd or self.surface is None:
            return
        target = self.surface.ensure(self.w, self.h)
        if not target:
            return
        paint_rect = (0, 0, self.w, self.h) if (rect is None or self.surface.resized) else rect
        try:
            self.on_paint(int(target), paint_rect)
        except Exception:  # noqa: BLE001 - 绘制失败不得中断消息循环，也要留痕
            _log_paint_failure()
        self.surface.present(self.hwnd, self.x, self.y)

    def invalidate(self, rect: tuple[int, int, int, int] | None = None) -> None:
        """局部重绘；分层窗口立即同步重绘，普通窗口走 InvalidateRect。"""
        if not self.hwnd:
            return
        if self.surface is not None:
            self.paint_now(rect)
            return
        if rect is None:
            W.InvalidateRect(T.HWND(self.hwnd), None, False)
            return
        rc = T.RECT(rect[0], rect[1], rect[2], rect[3])
        W.InvalidateRect(T.HWND(self.hwnd), ctypes.byref(rc), False)

    def set_timer(self, timer_id: int, ms: int) -> None:
        """注册窗口定时器并跟踪 ID。"""
        if self.hwnd:
            W.SetTimer(T.HWND(self.hwnd), T.UINT_PTR(timer_id), T.UINT(ms), None)
            self._timers.add(int(timer_id))

    def kill_timer(self, timer_id: int) -> None:
        """注销窗口定时器并移除跟踪。"""
        if self.hwnd:
            W.KillTimer(T.HWND(self.hwnd), T.UINT_PTR(timer_id))
        self._timers.discard(int(timer_id))

    def run_message_loop(self) -> int:
        """运行标准 Win32 消息循环，返回退出码。"""
        msg = T.MSG()
        while True:
            result = W.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result <= 0:
                return int(msg.wParam)
            W.TranslateMessage(ctypes.byref(msg))
            W.DispatchMessageW(ctypes.byref(msg))

    def on_message(self, msg: int, wparam: int, lparam: int) -> int:
        """默认消息分发，子类可覆盖以处理自定义消息。"""
        if msg == T.WM_SETCURSOR:
            # 显式重置为标准箭头并短路 DefWindowProc，防止沿用 Explorer 忙光标。
            W.set_arrow_cursor()
            return 1
        if msg == T.WM_PAINT:
            ps = T.PAINTSTRUCT()
            hdc = W.BeginPaint(T.HWND(self.hwnd), ctypes.byref(ps))
            try:
                rc = ps.rcPaint
                if self.surface is not None:
                    rect = (rc.left, rc.top, rc.right, rc.bottom)
                    self.paint_now(None if rect[2] <= rect[0] or rect[3] <= rect[1] else rect)
                else:
                    self.on_paint(int(hdc or 0), (rc.left, rc.top, rc.right, rc.bottom))
            finally:
                W.EndPaint(T.HWND(self.hwnd), ctypes.byref(ps))
            return 0
        if msg == T.WM_ERASEBKGND:
            return 1
        if msg == T.WM_TIMER:
            self.on_timer(int(wparam))
            return 0
        if msg == T.WM_LBUTTONDOWN:
            self.on_lbutton_down(W.GET_X_LPARAM(lparam), W.GET_Y_LPARAM(lparam))
            return 0
        if msg == T.WM_LBUTTONUP:
            self.on_lbutton_up(W.GET_X_LPARAM(lparam), W.GET_Y_LPARAM(lparam))
            return 0
        if msg == T.WM_LBUTTONDBLCLK:
            self.on_lbutton_dblclk(W.GET_X_LPARAM(lparam), W.GET_Y_LPARAM(lparam))
            return 0
        if msg == T.WM_MOUSEMOVE:
            self.on_mouse_move(W.GET_X_LPARAM(lparam), W.GET_Y_LPARAM(lparam))
            return 0
        if msg == T.WM_RBUTTONUP:
            self.on_rbutton_up(W.GET_X_LPARAM(lparam), W.GET_Y_LPARAM(lparam))
            return 0
        if msg == T.WM_MOUSEWHEEL:
            delta = (int(wparam) >> 16) & 0xFFFF
            if delta >= 0x8000:
                delta -= 0x10000
            pt = T.POINT(W.GET_X_LPARAM(lparam), W.GET_Y_LPARAM(lparam))
            if self.hwnd:
                W.ScreenToClient(T.HWND(self.hwnd), ctypes.byref(pt))
            self.on_mouse_wheel(delta, int(pt.x), int(pt.y))
            return 0
        if msg == T.WM_DPICHANGED:
            self.on_dpi_changed(int(wparam & 0xFFFF))
            return 0
        if msg == T.WM_CLOSE:
            self.destroy()
            return 0
        if msg == T.WM_DESTROY:
            if not self._destroyed:
                self._destroyed = True
                self.release_surface()
                for tid in tuple(self._timers):
                    self.kill_timer(tid)
                self.on_destroy()
                _WINDOW_REGISTRY.pop(self.hwnd, None)
                W.PostQuitMessage(0)
            return 0
        return int(W.DefWindowProcW(T.HWND(self.hwnd), T.UINT(msg), T.WPARAM(wparam), T.LPARAM(lparam)))

    def on_paint(self, hdc: int, paint_rect: tuple[int, int, int, int]) -> None:
        """绘制客户区；由子类实现。"""

    def on_timer(self, timer_id: int) -> None:
        """定时器回调；由子类实现。"""

    def on_lbutton_down(self, x: int, y: int) -> None:
        """鼠标左键按下；由子类实现。"""

    def on_lbutton_up(self, x: int, y: int) -> None:
        """鼠标左键释放；由子类实现。"""

    def on_lbutton_dblclk(self, x: int, y: int) -> None:
        """鼠标左键双击；由子类实现。"""

    def on_rbutton_up(self, x: int, y: int) -> None:
        """鼠标右键释放；由子类实现。"""

    def on_mouse_move(self, x: int, y: int) -> None:
        """鼠标移动；由子类实现。"""

    def on_mouse_wheel(self, delta: int, x: int, y: int) -> None:
        """鼠标滚轮；由子类实现。"""

    def on_dpi_changed(self, dpi: int) -> None:
        """DPI 变更；由子类实现。"""
        self.dpi = dpi

    def release_surface(self) -> None:
        """释放离屏画布占用的 GDI 资源。"""
        if self.surface is not None:
            self.surface.release()
            self.surface = None

    def on_destroy(self) -> None:
        """窗口销毁前释放 GDI 等资源；由子类实现。"""

    def destroy(self) -> None:
        """主动销毁窗口。"""
        if self.hwnd and W.IsWindow(T.HWND(self.hwnd)):
            W.DestroyWindow(T.HWND(self.hwnd))
