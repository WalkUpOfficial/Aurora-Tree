"""Qt 绑定选择、控件样式、item 角色常量、窗口外观的 Win32 调用。"""
from __future__ import annotations

import sys

try:  # 优先 PyQt6
    from PyQt6 import QtCore, QtGui, QtWidgets

    QT_BINDING = "PyQt6"
except ImportError:  # 回退 PySide6
    try:
        from PySide6 import QtCore, QtGui, QtWidgets

        QT_BINDING = "PySide6"
    except ImportError:
        raise SystemExit("缺少 Qt 绑定，请先安装：pip install PyQt6") from None

ROLE_PATH = QtCore.Qt.ItemDataRole.UserRole
# 树里显示的是完整路径，但重命名时编辑的只是末级名字，所以名字单独存一格
ROLE_NAME = QtCore.Qt.ItemDataRole.UserRole + 1


def apply_style(app) -> str:
    """固定用 windowsvista —— Qt 里 Vista / 7 / 8 共用的那套原生控件外观。

    没有就退回 windows11，再没有就交给 Qt 自己决定。
    """
    styles = {name.lower(): name for name in QtWidgets.QStyleFactory.keys()}
    for candidate in ("windowsvista", "windows11"):
        if candidate in styles:
            try:
                app.setStyle(styles[candidate])
            except Exception:  # 换样式失败就保持原样，别把启动搞崩
                pass
            break
    return app.style().objectName()


# Windows 11 会给顶层窗口自动加圆角；Win10 是直角。
# 要 Win10 那种直角，交给 DWM 自己画：DWMWA_WINDOW_CORNER_PREFERENCE = DWMWCP_DONOTROUND。
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_DONOTROUND = 1


def square_corners(widget) -> bool:
    """把顶层窗口的圆角关掉（Win11 生效，Win10 上本来就没有，调用无副作用）。"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        hwnd = int(widget.winId())
        preference = ctypes.c_int(DWMWCP_DONOTROUND)
        result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(preference),
            ctypes.sizeof(preference),
        )
        return result == 0
    except Exception:  # 老系统 / 没有 DWM 时安静地保持系统默认
        return False
