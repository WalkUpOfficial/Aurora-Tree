"""启动 / F5 强制刷新时的加载小窗：一条经典风格的确定进度条。

进度条是 "确定" 模式（0–100 真实推进），配合 `windowsvista` 样式，
就是那条经典的绿色方块条——每一格都对应真做完的一步，不跑马、不兜圈。
窗口就一小块，带系统标题栏，不铺满屏幕。
"""
from __future__ import annotations

import time

from qt import QtCore, QtGui, QtWidgets

WINDOW_WIDTH = 340
BAR_HEIGHT = 16
PROGRESS_RANGE = 100
# 每推一格停这么久，看得清走到哪一步了
STEP_DELAY_MS = 1000
# 每格用多久"涨"上去（这段时间算在 STEP_DELAY_MS 里）
ANIM_MS = 450
# 逐帧的颗粒度
FRAME_MS = 10
# 加载完别立刻关：至少亮这么久，让人看得见进度条爬到头
MIN_VISIBLE_MS = 1000


class ProgressWindow(QtWidgets.QWidget):
    """小加载窗：一行文字 + 一条经典进度条。"""

    def __init__(self, text: str = "正在加载…", parent=None):
        flags = QtCore.Qt.WindowType.Dialog
        if parent is None:
            # 启动阶段还没有主窗，别被别的窗口盖住
            flags |= QtCore.Qt.WindowType.WindowStaysOnTopHint
        super().__init__(parent, flags)
        self._shown_at = time.monotonic()
        self.setWindowTitle("Aurora-Tree")
        self.setWindowFlag(QtCore.Qt.WindowType.WindowContextHelpButtonHint, False)
        self.setFixedWidth(WINDOW_WIDTH)
        # 一共要停好几秒，期间别让主窗的快捷键/右键在半拆的状态上乱动
        self.setWindowModality(QtCore.Qt.WindowModality.ApplicationModal)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        self.label = QtWidgets.QLabel(text)
        self.bar = QtWidgets.QProgressBar()
        # 确定进度：0–100 真实推进，windowsvista 样式下就是经典的绿色方块条
        self.bar.setRange(0, PROGRESS_RANGE)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(BAR_HEIGHT)

        layout.addWidget(self.label)
        layout.addWidget(self.bar)
        self.setFixedHeight(self.sizeHint().height())

    def set_text(self, text: str) -> None:
        self.label.setText(text)

    def set_percent(self, percent: int, text: str | None = None, delay_ms: int = STEP_DELAY_MS) -> None:
        """平滑爬到某个百分比，然后在这一格停一会儿，让人看得清。"""
        value = max(0, min(PROGRESS_RANGE, int(percent)))
        if text:
            self.label.setText(text)
        start = self.bar.value()
        if value != start:
            # 先花一小段真时间把这一格"涨"上去，不要瞬移
            span = min(ANIM_MS, delay_ms) if delay_ms > 0 else ANIM_MS
            self._animate_to(start, value, span)
            delay_ms -= span
        if delay_ms > 0:
            self.dwell(delay_ms)

    def _animate_to(self, start: int, target: int, milliseconds: int) -> None:
        """从 start 逐帧爬到 target（先快后慢），每帧都真刷出去。"""
        span = max(1, milliseconds) / 1000.0
        began = time.monotonic()
        while True:
            ratio = min(1.0, (time.monotonic() - began) / span)
            eased = 1 - (1 - ratio) ** 3
            self.bar.setValue(round(start + (target - start) * eased))
            pump(1)
            if ratio >= 1.0:
                break
            QtCore.QThread.msleep(FRAME_MS)
        self.bar.setValue(target)
        pump(1)

    def dwell(self, milliseconds: int = STEP_DELAY_MS) -> None:
        """原地停一会儿；期间照常跑事件循环，窗口不假死。"""
        self._wait_until(time.monotonic() + max(0, milliseconds) / 1000.0)

    def _wait_until(self, deadline: float) -> None:
        while True:
            if deadline - time.monotonic() <= 0:
                return
            pump(1)
            QtCore.QThread.msleep(FRAME_MS)

    def center_on(self, widget=None) -> None:
        """有主窗就压在主窗正中，没有就落在屏幕正中。"""
        if widget is not None and widget.isVisible():
            frame = widget.frameGeometry()
            self.move(frame.center() - self.rect().center())
            return
        screen = QtGui.QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.center() - self.rect().center())

    def keyPressEvent(self, event):
        # 加载窗不给关：按 Esc 别把进度条关了留个空壳
        event.ignore()

    def wait_minimum(self, minimum_ms: int = MIN_VISIBLE_MS) -> None:
        """亮够 minimum_ms 再走；已经在屏幕上待够了就不再多等。"""
        self._wait_until(self._shown_at + minimum_ms / 1000.0)


def show_progress(text: str = "正在加载…", parent=None) -> ProgressWindow:
    """把加载窗亮出来，并先跑一轮事件循环，保证它真的画出来。"""
    window = ProgressWindow(text, parent)
    window.center_on(parent)
    window.show()
    window.raise_()
    pump()
    return window


def set_percent(window: ProgressWindow | None, percent: int, text: str | None = None) -> None:
    """给进度窗推一格；window 为 None（没亮窗）时什么都不做。"""
    if window is not None:
        window.set_percent(percent, text)


def close_progress(window: ProgressWindow | None, minimum_ms: int = MIN_VISIBLE_MS) -> None:
    if window is None:
        return
    window.set_percent(PROGRESS_RANGE)  # 收尾时满格，别停在半路上
    window.wait_minimum(minimum_ms)
    window.hide()
    window.deleteLater()
    pump()


def pump(rounds: int = 3) -> None:
    """手工跑几圈事件循环：进度条靠事件循环才会动。"""
    app = QtWidgets.QApplication.instance()
    if app is None:
        return
    for _ in range(rounds):
        app.processEvents()
