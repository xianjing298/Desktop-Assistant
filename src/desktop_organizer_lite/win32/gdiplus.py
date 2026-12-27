# -*- coding: utf-8 -*-
"""GDI+ 最小绑定：仅用于把 HICON 高质量重采样到目标像素尺寸。

GDI+ 是 Windows 自带组件（gdiplus.dll），不引入第三方依赖，也不触碰网络。
GDI+ 内部位图为预乘 alpha，因此缩放时 alpha 加权正确，不会出现黑边或白边；
这正好补上 DrawIconEx 只能按 DC 拉伸模式（默认最近邻）缩放、边缘出锯齿的短板。
"""

from __future__ import annotations

import atexit
import ctypes

from . import types as T

_gdiplus = ctypes.WinDLL("gdiplus", use_last_error=True)


class GdiplusStartupInput(ctypes.Structure):
    """GDI+ 启动参数，仅填版本号，其余取默认。"""

    _fields_ = [
        ("GdiplusVersion", ctypes.c_uint32),
        ("DebugEventCallback", ctypes.c_void_p),
        ("SuppressBackgroundThread", ctypes.c_int),
        ("SuppressExternalCodecs", ctypes.c_int),
    ]


GdiplusStartup = _gdiplus.GdiplusStartup
GdiplusStartup.argtypes = [
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.POINTER(GdiplusStartupInput),
    ctypes.c_void_p,
]
GdiplusStartup.restype = ctypes.c_int

GdiplusShutdown = _gdiplus.GdiplusShutdown
GdiplusShutdown.argtypes = [ctypes.c_void_p]
GdiplusShutdown.restype = None

GdipCreateBitmapFromHICON = _gdiplus.GdipCreateBitmapFromHICON
GdipCreateBitmapFromHICON.argtypes = [T.HICON, ctypes.POINTER(ctypes.c_void_p)]
GdipCreateBitmapFromHICON.restype = ctypes.c_int

GdipCreateBitmapFromScan0 = _gdiplus.GdipCreateBitmapFromScan0
GdipCreateBitmapFromScan0.argtypes = [
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
]
GdipCreateBitmapFromScan0.restype = ctypes.c_int

GdipGetImageGraphicsContext = _gdiplus.GdipGetImageGraphicsContext
GdipGetImageGraphicsContext.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
GdipGetImageGraphicsContext.restype = ctypes.c_int

GdipSetInterpolationMode = _gdiplus.GdipSetInterpolationMode
GdipSetInterpolationMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
GdipSetInterpolationMode.restype = ctypes.c_int

GdipSetPixelOffsetMode = _gdiplus.GdipSetPixelOffsetMode
GdipSetPixelOffsetMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
GdipSetPixelOffsetMode.restype = ctypes.c_int

GdipSetCompositingMode = _gdiplus.GdipSetCompositingMode
GdipSetCompositingMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
GdipSetCompositingMode.restype = ctypes.c_int

GdipGraphicsClear = _gdiplus.GdipGraphicsClear
GdipGraphicsClear.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
GdipGraphicsClear.restype = ctypes.c_int

GdipDrawImageRectI = _gdiplus.GdipDrawImageRectI
GdipDrawImageRectI.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
]
GdipDrawImageRectI.restype = ctypes.c_int

GdipCreateHICONFromBitmap = _gdiplus.GdipCreateHICONFromBitmap
GdipCreateHICONFromBitmap.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
GdipCreateHICONFromBitmap.restype = ctypes.c_int

GdipCreateHBITMAPFromBitmap = _gdiplus.GdipCreateHBITMAPFromBitmap
GdipCreateHBITMAPFromBitmap.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32,
]
GdipCreateHBITMAPFromBitmap.restype = ctypes.c_int

GdipDeleteGraphics = _gdiplus.GdipDeleteGraphics
GdipDeleteGraphics.argtypes = [ctypes.c_void_p]
GdipDeleteGraphics.restype = ctypes.c_int

GdipDisposeImage = _gdiplus.GdipDisposeImage
GdipDisposeImage.argtypes = [ctypes.c_void_p]
GdipDisposeImage.restype = ctypes.c_int
GdipCreateFromHDC = _gdiplus.GdipCreateFromHDC
GdipCreateFromHDC.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
GdipCreateFromHDC.restype = ctypes.c_int

# 枚举值（GdiplusEnums.h）
PIXEL_FORMAT_32BPP_ARGB = 0x0026200A
INTERPOLATION_HIGH_QUALITY_BICUBIC = 7
PIXEL_OFFSET_HIGH_QUALITY = 2
COMPOSITING_SOURCE_COPY = 1
COMPOSITING_SOURCE_OVER = 0

_token: ctypes.c_void_p = ctypes.c_void_p(0)
_started: bool = False


class GdipRect(ctypes.Structure):
    """GDI+ GpRect（像素坐标，right/bottom 为开区间）。"""

    _fields_ = [
        ("X", ctypes.c_int), ("Y", ctypes.c_int),
        ("Width", ctypes.c_int), ("Height", ctypes.c_int),
    ]


class BitmapData(ctypes.Structure):
    """GDI+ BitmapData，用于按位读取像素。"""

    _fields_ = [
        ("Width", ctypes.c_uint), ("Height", ctypes.c_uint),
        ("Stride", ctypes.c_int), ("PixelFormat", ctypes.c_int),
        ("Scan0", ctypes.c_void_p), ("Reserved", ctypes.c_void_p),
    ]


GdipBitmapLockBits = _gdiplus.GdipBitmapLockBits
GdipBitmapLockBits.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(GdipRect), ctypes.c_uint, ctypes.c_int,
    ctypes.POINTER(BitmapData),
]
GdipBitmapLockBits.restype = ctypes.c_int

GdipBitmapUnlockBits = _gdiplus.GdipBitmapUnlockBits
GdipBitmapUnlockBits.argtypes = [ctypes.c_void_p, ctypes.POINTER(BitmapData)]
GdipBitmapUnlockBits.restype = ctypes.c_int

GdipGetImageWidth = _gdiplus.GdipGetImageWidth
GdipGetImageWidth.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
GdipGetImageWidth.restype = ctypes.c_int

GdipGetImageHeight = _gdiplus.GdipGetImageHeight
GdipGetImageHeight.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
GdipGetImageHeight.restype = ctypes.c_int

IMAGE_LOCK_MODE_READ = 1


def content_extent(hicon: int) -> tuple[int, int, int] | None:
    """返回图标不透明内容的外接尺寸与画布边长 (宽, 高, 画布)。

    部分 .lnk 的「256 图标」其实是把一张 16×16 小图贴在 256 画布左上角，
    直接缩放会得到一个小点；调用方据此判断并回退到 48 图标列表。
    """
    if not hicon:
        return None
    if not ensure_started():
        return None
    bitmap = ctypes.c_void_p()
    if GdipCreateBitmapFromHICON(T.HICON(hicon), ctypes.byref(bitmap)) != 0 or not bitmap.value:
        return None
    data = BitmapData()
    try:
        width = ctypes.c_uint()
        height = ctypes.c_uint()
        GdipGetImageWidth(bitmap, ctypes.byref(width))
        GdipGetImageHeight(bitmap, ctypes.byref(height))
        if not width.value or not height.value:
            return None
        rect = GdipRect(0, 0, int(width.value), int(height.value))
        if GdipBitmapLockBits(
            bitmap, ctypes.byref(rect), IMAGE_LOCK_MODE_READ,
            PIXEL_FORMAT_32BPP_ARGB, ctypes.byref(data),
        ) != 0:
            return None
        try:
            min_x, min_y = width.value, height.value
            max_x = max_y = -1
            stride = int(data.Stride)
            base = ctypes.cast(data.Scan0, ctypes.POINTER(ctypes.c_ubyte))
            for y in range(int(height.value)):
                row = ctypes.string_at(
                    ctypes.addressof(base.contents) + y * stride, int(width.value) * 4
                )
                alpha = row[3::4]
                if max(alpha) == 0:
                    continue
                if y < min_y:
                    min_y = y
                max_y = y
                first = min(i for i, a in enumerate(alpha) if a)
                last = max(i for i, a in enumerate(alpha) if a)
                if first < min_x:
                    min_x = first
                if last > max_x:
                    max_x = last
        finally:
            GdipBitmapUnlockBits(bitmap, ctypes.byref(data))
        if max_x < 0 or max_y < 0:
            return (0, 0, int(width.value))
        return (max_x - min_x + 1, max_y - min_y + 1, int(width.value))
    except (OSError, ValueError, AttributeError):
        return None
    finally:
        if bitmap.value:
            GdipDisposeImage(bitmap)

def ensure_started() -> bool:
    """惰性启动 GDI+，失败返回 False（调用方据此回退 DrawIconEx）。"""
    global _started, _token
    if _started:
        return True
    try:
        token = ctypes.c_void_p()
        params = GdiplusStartupInput(1, None, 0, 0)
        if GdiplusStartup(ctypes.byref(token), ctypes.byref(params), None) != 0:
            return False
        if not token.value:
            return False
        _token = token
        _started = True
        atexit.register(shutdown)
        return True
    except (OSError, ValueError, AttributeError):
        return False


def shutdown() -> None:
    """进程退出前释放 GDI+（只在已启动时调用）。"""
    global _started, _token
    if not _started:
        return
    try:
        GdiplusShutdown(_token)
    except (OSError, ValueError):
        pass
    _started = False
    _token = ctypes.c_void_p(0)


def is_available() -> bool:
    """返回 GDI+ 是否可用。"""
    return ensure_started()


def rasterize_hicon(hicon: int, size: int, background: int = 0) -> int | None:
    """把 HICON 高质量缩放到 size×size，返回新的 HICON（调用方须 DestroyIcon）。

    失败返回 None，由调用方回退到 DrawIconEx 直绘原图。
    """
    if not hicon or int(size) <= 0:
        return None
    if not ensure_started():
        return None
    px = int(size)
    source = ctypes.c_void_p()
    target = ctypes.c_void_p()
    graphics = ctypes.c_void_p()
    result = ctypes.c_void_p()
    try:
        if GdipCreateBitmapFromHICON(T.HICON(hicon), ctypes.byref(source)) != 0:
            return None
        if not source.value:
            return None
        if GdipCreateBitmapFromScan0(
            px, px, 0, PIXEL_FORMAT_32BPP_ARGB, None, ctypes.byref(target)
        ) != 0 or not target.value:
            return None
        if GdipGetImageGraphicsContext(target, ctypes.byref(graphics)) != 0 or not graphics.value:
            return None
        GdipSetInterpolationMode(graphics, INTERPOLATION_HIGH_QUALITY_BICUBIC)
        GdipSetPixelOffsetMode(graphics, PIXEL_OFFSET_HIGH_QUALITY)
        if background:
            GdipGraphicsClear(graphics, ctypes.c_uint32(background))
            GdipSetCompositingMode(graphics, COMPOSITING_SOURCE_OVER)
        else:
            GdipSetCompositingMode(graphics, COMPOSITING_SOURCE_COPY)
        if GdipDrawImageRectI(graphics, source, 0, 0, px, px) != 0:
            return None
        # 先释放 Graphics 再取 HICON，避免位图仍被绘制上下文引用。
        GdipDeleteGraphics(graphics)
        graphics = ctypes.c_void_p(0)
        if GdipCreateHICONFromBitmap(target, ctypes.byref(result)) != 0:
            return None
        if not result.value:
            return None
        return int(result.value)
    except (OSError, ValueError, AttributeError):
        return None
    finally:
        if graphics.value:
            GdipDeleteGraphics(graphics)
        if target.value:
            GdipDisposeImage(target)
        if source.value:
            GdipDisposeImage(source)

def rasterize_bitmap(hicon: int, size: int, background: int = 0) -> int | None:
    """把 HICON 高质量缩放到 size×size，返回 32bpp HBITMAP（DeleteObject 释放）。

    ``background`` 为 0 时保留透明（预乘 alpha），非 0 时先用该 ARGB 填底再合成，
    得到完全不透明的位图（部分分层窗口上按像素 alpha 合成会发黑，用底色预合成规避）。
    """
    if not hicon or int(size) <= 0:
        return None
    if not ensure_started():
        return None
    px = int(size)
    source = ctypes.c_void_p()
    target = ctypes.c_void_p()
    graphics = ctypes.c_void_p()
    result = ctypes.c_void_p()
    try:
        if GdipCreateBitmapFromHICON(T.HICON(hicon), ctypes.byref(source)) != 0:
            return None
        if not source.value:
            return None
        if GdipCreateBitmapFromScan0(
            px, px, 0, PIXEL_FORMAT_32BPP_ARGB, None, ctypes.byref(target)
        ) != 0 or not target.value:
            return None
        if GdipGetImageGraphicsContext(target, ctypes.byref(graphics)) != 0 or not graphics.value:
            return None
        GdipSetInterpolationMode(graphics, INTERPOLATION_HIGH_QUALITY_BICUBIC)
        GdipSetPixelOffsetMode(graphics, PIXEL_OFFSET_HIGH_QUALITY)
        if background:
            GdipGraphicsClear(graphics, ctypes.c_uint32(background))
            GdipSetCompositingMode(graphics, COMPOSITING_SOURCE_OVER)
        else:
            GdipSetCompositingMode(graphics, COMPOSITING_SOURCE_COPY)
        if GdipDrawImageRectI(graphics, source, 0, 0, px, px) != 0:
            return None
        GdipDeleteGraphics(graphics)
        graphics = ctypes.c_void_p(0)
        if GdipCreateHBITMAPFromBitmap(target, ctypes.byref(result), 0) != 0:
            return None
        if not result.value:
            return None
        return int(result.value)
    except (OSError, ValueError, AttributeError):
        return None
    finally:
        if graphics.value:
            GdipDeleteGraphics(graphics)
        if target.value:
            GdipDisposeImage(target)
        if source.value:
            GdipDisposeImage(source)
def render_icon_bitmap(hicon: int, size: int, background: int = 0) -> int | None:
    """把 HICON 高质量缩放到 size×size，返回 GDI+ 位图句柄（保留透明通道）。

    交给 GDI+ 直接画到窗口 DC，由 GDI+ 自己做按像素 alpha 合成，
    不依赖 GDI 位图贴图，避免分层窗口上出现黑底。
    """
    if not hicon or int(size) <= 0:
        return None
    if not ensure_started():
        return None
    px = int(size)
    source = ctypes.c_void_p()
    target = ctypes.c_void_p()
    graphics = ctypes.c_void_p()
    try:
        if GdipCreateBitmapFromHICON(T.HICON(hicon), ctypes.byref(source)) != 0:
            return None
        if not source.value:
            return None
        if GdipCreateBitmapFromScan0(
            px, px, 0, PIXEL_FORMAT_32BPP_ARGB, None, ctypes.byref(target)
        ) != 0 or not target.value:
            return None
        if GdipGetImageGraphicsContext(target, ctypes.byref(graphics)) != 0 or not graphics.value:
            return None
        GdipSetInterpolationMode(graphics, INTERPOLATION_HIGH_QUALITY_BICUBIC)
        GdipSetPixelOffsetMode(graphics, PIXEL_OFFSET_HIGH_QUALITY)
        if background:
            GdipGraphicsClear(graphics, ctypes.c_uint32(int(background)))
            GdipSetCompositingMode(graphics, COMPOSITING_SOURCE_OVER)
        else:
            GdipSetCompositingMode(graphics, COMPOSITING_SOURCE_COPY)
        if GdipDrawImageRectI(graphics, source, 0, 0, px, px) != 0:
            return None
        return int(target.value)
    except (OSError, ValueError, AttributeError):
        return None
    finally:
        if graphics.value:
            GdipDeleteGraphics(graphics)
        if source.value:
            GdipDisposeImage(source)


def render_icon_flat(hicon: int, size: int, background: int = 0) -> int | None:
    """先用 DrawIconEx 把图标按原尺寸铺到纯底色上，再用 GDI+ 双三次缩放到 size。

    这样透明区就是卡片底色本身，既不会出现黑方块，也能得到平滑的边缘。
    """
    if not hicon or int(size) <= 0:
        return None
    if not ensure_started():
        return None
    from . import api as W

    px = int(size)
    natural_w, natural_h = W.icon_natural_size(hicon)
    canvas = max(px, natural_w, natural_h, 16)
    bitmap, dc, bits = W.flatten_icon(hicon, canvas, background or 0)
    if not bitmap:
        return None
    source = ctypes.c_void_p()
    target = ctypes.c_void_p()
    graphics = ctypes.c_void_p()
    try:
        W.draw_icon(dc, hicon, 0, 0, natural_w or canvas, natural_h or canvas)
        W.GdiFlush()
        if GdipCreateBitmapFromScan0(
            canvas, canvas, canvas * 4, PIXEL_FORMAT_32BPP_ARGB,
            ctypes.c_void_p(bits), ctypes.byref(source),
        ) != 0 or not source.value:
            return None
        if GdipCreateBitmapFromScan0(
            px, px, 0, PIXEL_FORMAT_32BPP_ARGB, None, ctypes.byref(target)
        ) != 0 or not target.value:
            return None
        if GdipGetImageGraphicsContext(target, ctypes.byref(graphics)) != 0 or not graphics.value:
            return None
        GdipSetInterpolationMode(graphics, INTERPOLATION_HIGH_QUALITY_BICUBIC)
        GdipSetPixelOffsetMode(graphics, PIXEL_OFFSET_HIGH_QUALITY)
        GdipSetCompositingMode(graphics, COMPOSITING_SOURCE_COPY)
        # 画布尺寸就等于图标实际尺寸（或更大的显示尺寸），整块缩放即可。
        if GdipDrawImageRectI(graphics, source, 0, 0, px, px) != 0:
            return None
        return int(target.value)
    except (OSError, ValueError, AttributeError):
        return None
    finally:
        if graphics.value:
            GdipDeleteGraphics(graphics)
        if target.value:
            GdipDisposeImage(target)
        # source 只借用 DIB 内存，必须先释放再删位图。
        if source.value:
            GdipDisposeImage(source)
        if dc:
            W.DeleteDC(T.HDC(dc))
        if bitmap:
            W.DeleteObject(T.HANDLE(bitmap))


def render_icon_pixels(hicon: int, size: int, background: int = 0) -> bytes | None:
    """返回 size×size 的 32bpp 顶行向像素数据（底色已预合成，完全不透明）。

    做法：先用 DrawIconEx 把图标按原尺寸铺到纯底色 DIB 上，再用 GDI+ 双三次
    缩放到一块自带内存缓冲的位图里，最后直接读缓冲。全程不碰锁位/贴图 API，
    透明区就是格子底色，既无黑块也无锯齿。
    """
    if not hicon or int(size) <= 0:
        return None
    if not ensure_started():
        return None
    from . import api as W

    px = int(size)
    natural_w, natural_h = W.icon_natural_size(hicon)
    canvas = max(px, natural_w, natural_h, 16)
    bitmap, dc, bits = W.flatten_icon(hicon, canvas, background or 0)
    if not bitmap:
        return None
    source = ctypes.c_void_p()
    target = ctypes.c_void_p()
    graphics = ctypes.c_void_p()
    out = ctypes.create_string_buffer(px * px * 4)
    try:
        W.draw_icon(dc, hicon, 0, 0, natural_w or canvas, natural_h or canvas)
        W.GdiFlush()
        # GDI 绘制不会写 alpha，这里整片置为不透明，保证后续合成是纯底色结果。
        W.force_dib_opaque(bits, canvas, canvas)
        if GdipCreateBitmapFromScan0(
            canvas, canvas, canvas * 4, PIXEL_FORMAT_32BPP_ARGB,
            ctypes.c_void_p(bits), ctypes.byref(source),
        ) != 0 or not source.value:
            return None
        if GdipCreateBitmapFromScan0(
            px, px, px * 4, PIXEL_FORMAT_32BPP_ARGB,
            ctypes.cast(out, ctypes.c_void_p), ctypes.byref(target),
        ) != 0 or not target.value:
            return None
        if GdipGetImageGraphicsContext(target, ctypes.byref(graphics)) != 0 or not graphics.value:
            return None
        GdipSetInterpolationMode(graphics, INTERPOLATION_HIGH_QUALITY_BICUBIC)
        GdipSetPixelOffsetMode(graphics, PIXEL_OFFSET_HIGH_QUALITY)
        GdipSetCompositingMode(graphics, COMPOSITING_SOURCE_COPY)
        if GdipDrawImageRectI(graphics, source, 0, 0, px, px) != 0:
            return None
        GdipDeleteGraphics(graphics)
        graphics = ctypes.c_void_p(0)
        return bytes(out.raw)
    except (OSError, ValueError, AttributeError):
        return None
    finally:
        if graphics.value:
            GdipDeleteGraphics(graphics)
        if target.value:
            GdipDisposeImage(target)
        if source.value:
            GdipDisposeImage(source)
        if dc:
            W.DeleteDC(T.HDC(dc))
        if bitmap:
            W.DeleteObject(T.HANDLE(bitmap))


def dispose_bitmap(bitmap: int) -> None:
    """释放 render_icon_bitmap 返回的位图。"""
    if bitmap:
        GdipDisposeImage(ctypes.c_void_p(int(bitmap)))


def draw_bitmap(hdc: int, bitmap: int, x: int, y: int, width: int, height: int) -> bool:
    """把 GDI+ 位图按像素 alpha 合成到目标 DC。"""
    if not hdc or not bitmap:
        return False
    if not ensure_started():
        return False
    graphics = ctypes.c_void_p()
    try:
        if GdipCreateFromHDC(ctypes.c_void_p(int(hdc)), ctypes.byref(graphics)) != 0:
            return False
        if not graphics.value:
            return False
        GdipSetInterpolationMode(graphics, INTERPOLATION_HIGH_QUALITY_BICUBIC)
        GdipSetPixelOffsetMode(graphics, PIXEL_OFFSET_HIGH_QUALITY)
        GdipSetCompositingMode(graphics, COMPOSITING_SOURCE_OVER)
        result = GdipDrawImageRectI(
            graphics, ctypes.c_void_p(int(bitmap)), int(x), int(y), int(width), int(height),
        )
        return result == 0
    except (OSError, ValueError, AttributeError):
        return False
    finally:
        if graphics.value:
            GdipDeleteGraphics(graphics)
class BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


def render_icon_dib(hicon: int, size: int, background: int = 0):
    """返回 (32bpp 顶行向像素缓冲, 边长)：GDI+ 高质量缩放并与底色合成后拷出像素。

    先由 GDI+ 自建位图（底色合成可靠），再用 LockBits 拷出像素，
    最后用 SetDIBitsToDevice 直接贴图，全程不依赖窗口 alpha 语义。
    """
    if not hicon or int(size) <= 0:
        return None
    if not ensure_started():
        return None
    px = int(size)
    stride = px * 4
    bitmap = render_icon_bitmap(hicon, px, background)
    if not bitmap:
        return None
    data = BitmapData()
    buffer = ctypes.create_string_buffer(stride * px)
    locked = False
    try:
        if GdipBitmapLockBits(
            ctypes.c_void_p(int(bitmap)), ctypes.byref(GdipRect(0, 0, px, px)),
            IMAGE_LOCK_MODE_READ, PIXEL_FORMAT_32BPP_ARGB, ctypes.byref(data),
        ) != 0:
            return None
        locked = True
        source_stride = (int(data.Stride) if data.Stride else stride)
        raw = ctypes.string_at(data.Scan0, source_stride * px)
        for row in range(px):
            offset = row * source_stride
            buffer[row * stride:(row + 1) * stride] = raw[offset:offset + stride]
        return buffer, px
    except (OSError, ValueError, AttributeError):
        return None
    finally:
        if locked:
            GdipBitmapUnlockBits(ctypes.c_void_p(int(bitmap)), ctypes.byref(data))
        dispose_bitmap(bitmap)

def draw_pixels(hdc: int, buffer, size: int, x: int, y: int) -> bool:
    """用 SetDIBitsToDevice 把 32bpp 顶行向像素缓冲贴到 DC。"""
    if not hdc or buffer is None:
        return False
    if isinstance(buffer, (bytes, bytearray, memoryview)):
        raw = bytes(buffer)
        buffer = (ctypes.c_char * len(raw)).from_buffer_copy(raw)
    px = int(size)
    header = BitmapInfoHeader()
    header.biSize = ctypes.sizeof(BitmapInfoHeader)
    header.biWidth = px
    header.biHeight = -px
    header.biPlanes = 1
    header.biBitCount = 32
    header.biCompression = 0
    try:
        drawn = ctypes.windll.gdi32.SetDIBitsToDevice(
            ctypes.c_void_p(int(hdc)), int(x), int(y), px, px, 0, 0, 0, px,
            ctypes.byref(buffer), ctypes.byref(header), 0,
        )
        return drawn == px
    except (OSError, ValueError, AttributeError):
        return False
