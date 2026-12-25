"""Windows 原生右键菜单（TrackPopupMenuEx），支持子菜单；非 Windows 用 Qt 兜底。

用系统自己的菜单而不是 QMenu 自绘：阴影、动画、高 DPI、系统主题全交给系统。
"""
from __future__ import annotations

import sys

from qt import QtCore, QtWidgets

_MF_STRING = 0x0000
_MF_GRAYED = 0x0001
_MF_POPUP = 0x0010
_MF_SEPARATOR = 0x0800
_TPM_LEFTALIGN = 0x0000
_TPM_RIGHTBUTTON = 0x0002
_TPM_RETURNCMD = 0x0100
_WM_NULL = 0x0000


def _popup_native_menu(widget, entries, global_pos):
    """entries 里每项是 ("item", 文字, 是否可用) 或 ("sep",)。返回选中项下标。"""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.TrackPopupMenuEx.argtypes = [
        wintypes.HMENU,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        ctypes.c_void_p,
    ]
    user32.TrackPopupMenuEx.restype = ctypes.c_int
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL

    handle = user32.CreatePopupMenu()
    if not handle:
        return None

    command_to_index = {}
    command = 1
    try:
        for index, entry in enumerate(entries):
            if entry[0] == "sep":
                user32.AppendMenuW(handle, _MF_SEPARATOR, 0, None)
                continue
            _, label, enabled = entry
            flags = _MF_STRING | (0 if enabled else _MF_GRAYED)
            user32.AppendMenuW(handle, flags, command, label)
            command_to_index[command] = index
            command += 1

        hwnd = wintypes.HWND(int(widget.window().winId()))
        user32.SetForegroundWindow(hwnd)
        chosen = user32.TrackPopupMenuEx(
            handle,
            _TPM_RETURNCMD | _TPM_RIGHTBUTTON | _TPM_LEFTALIGN,
            int(global_pos.x()),
            int(global_pos.y()),
            hwnd,
            None,
        )
        # 系统菜单关掉后补一条空消息，避免菜单残留、窗口失去焦点
        user32.PostMessageW(hwnd, _WM_NULL, 0, 0)
        return command_to_index.get(chosen)
    finally:
        user32.DestroyMenu(handle)


def _popup_native_tree_menu(widget, entries, global_pos):
    """带子菜单的原生菜单。

    entries 每项是 {"key", "label", "enabled", "children"} 或 {"sep": True}；
    有 children 的那一项在系统里就是一个会自己展开的子菜单（鼠标停上去就弹）。
    """
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.TrackPopupMenuEx.argtypes = [
        wintypes.HMENU,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        ctypes.c_void_p,
    ]
    user32.TrackPopupMenuEx.restype = ctypes.c_int
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL

    commands: dict[int, str] = {}

    def fill(handle, items, counter):
        for entry in items:
            if entry.get("sep"):
                user32.AppendMenuW(handle, _MF_SEPARATOR, 0, None)
                continue
            children = entry.get("children")
            if children:
                sub = user32.CreatePopupMenu()
                counter = fill(sub, children, counter)
                flags = _MF_POPUP | (0 if entry.get("enabled", True) else _MF_GRAYED)
                user32.AppendMenuW(handle, flags, ctypes.c_size_t(int(sub)), entry["label"])
            else:
                flags = _MF_STRING | (0 if entry.get("enabled", True) else _MF_GRAYED)
                user32.AppendMenuW(handle, flags, counter, entry["label"])
                commands[counter] = entry["key"]
                counter += 1
        return counter

    handle = user32.CreatePopupMenu()
    if not handle:
        return None
    try:
        fill(handle, entries, 1)
        hwnd = wintypes.HWND(int(widget.window().winId()))
        user32.SetForegroundWindow(hwnd)
        chosen = user32.TrackPopupMenuEx(
            handle,
            _TPM_RETURNCMD | _TPM_RIGHTBUTTON | _TPM_LEFTALIGN,
            int(global_pos.x()),
            int(global_pos.y()),
            hwnd,
            None,
        )
        user32.PostMessageW(hwnd, _WM_NULL, 0, 0)
        return commands.get(int(chosen))
    finally:
        # DestroyMenu 会连子菜单一起销毁
        user32.DestroyMenu(handle)


def _popup_qt_tree_menu(widget, entries, global_pos):
    menu = QtWidgets.QMenu(widget)
    found: dict[object, str] = {}

    def fill(target, items):
        for entry in items:
            if entry.get("sep"):
                target.addSeparator()
                continue
            children = entry.get("children")
            if children:
                sub = target.addMenu(entry["label"])
                sub.setEnabled(entry.get("enabled", True))
                fill(sub, children)
            else:
                action = target.addAction(entry["label"])
                action.setEnabled(entry.get("enabled", True))
                found[action] = entry["key"]

    fill(menu, entries)
    chosen = menu.exec(global_pos)
    return found.get(chosen)


def popup_menu_tree(widget, entries, global_pos):
    if sys.platform == "win32":
        return _popup_native_tree_menu(widget, entries, global_pos)
    return _popup_qt_tree_menu(widget, entries, global_pos)


def _popup_qt_menu(widget, entries, global_pos):
    """非 Windows 平台的退路：用 Qt 自己的菜单，行为保持一致。"""
    menu = QtWidgets.QMenu(widget)
    created = []
    for entry in entries:
        if entry[0] == "sep":
            menu.addSeparator()
            created.append(None)
            continue
        action = menu.addAction(entry[1])
        action.setEnabled(entry[2])
        created.append(action)
    chosen = menu.exec(global_pos)
    if chosen is None:
        return None
    for index, action in enumerate(created):
        if action is chosen:
            return index
    return None


def popup_menu(widget, entries, global_pos):
    if sys.platform == "win32":
        return _popup_native_menu(widget, entries, global_pos)
    return _popup_qt_menu(widget, entries, global_pos)
