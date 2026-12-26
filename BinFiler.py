"""BinFiler —— `.bin` 数据文件的值选择窗：只选 True 或 False。

`.bin` 存的就是布尔值，只有两种可能，所以不套用通用那套「类型 + 输入框」对话框，
单独给一个小窗口：一个只有 True / False 两项的下拉框，选完点确定，
底下还有取消和还原默认值。

单独运行本文件可以直接看窗口：python BinFiler.py
"""
from __future__ import annotations

import sys

from document import TYPE_BOOL, Value
from qt import QtCore, QtWidgets, square_corners

DIALOG_WIDTH = 300


class _SquarePopupCombo(QtWidgets.QComboBox):
    """下拉条本身是独立的弹出窗口，Win11 会把它也圆角；
    这里只把弹出列表关掉圆角，窗口和控件外观都保持系统原样。"""

    def showPopup(self):
        super().showPopup()
        view = self.view()
        popup = view.window() if view is not None else None
        if popup is not None:
            square_corners(popup)


class BinDialog(QtWidgets.QDialog):
    """布尔值选择窗：列表里只有 True / False 两条，选中哪条就是哪个值。"""

    def __init__(
        self,
        parent=None,
        *,
        name: str = "内容",
        value: bool = False,
        default: bool = False,
        title: str = "编辑值",
    ):
        super().__init__(parent)
        self._default = bool(default)
        self.setWindowTitle(title)
        self.setWindowFlag(QtCore.Qt.WindowType.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(DIALOG_WIDTH)
        self._build_ui(name, value)

    def _build_ui(self, name: str, value: bool) -> None:
        caption = QtWidgets.QLabel(f"“{name}” 只能取下面两个值之一：")
        caption.setContentsMargins(0, 0, 0, 2)

        # 下拉框：只有 True / False 两项，文字就是这两个词，不挂 (1)/(0)
        self.combo = _SquarePopupCombo()
        self.combo.addItem("True", True)
        self.combo.addItem("False", False)
        self.combo.setCurrentIndex(0 if value else 1)

        # 左边还原默认值，右边确定 / 取消，跟系统对话框的习惯一致
        reset_button = QtWidgets.QPushButton("还原默认值")
        reset_button.setAutoDefault(False)
        reset_button.setToolTip(f"回到默认值：{'True' if self._default else 'False'}")
        reset_button.clicked.connect(self.reset_to_default)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("确定")
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        button_row = QtWidgets.QHBoxLayout()
        button_row.addWidget(reset_button)
        button_row.addStretch(1)
        button_row.addWidget(buttons)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 10)
        layout.setSpacing(8)
        layout.addWidget(caption)
        layout.addWidget(self.combo)
        layout.addLayout(button_row)

        self.setFixedWidth(DIALOG_WIDTH)
        self.adjustSize()

    def reset_to_default(self) -> None:
        self.combo.setCurrentIndex(0 if self._default else 1)

    def selected_value(self) -> bool:
        data = self.combo.currentData()
        if data is None:
            return self._default
        return bool(data)

    @property
    def value(self) -> Value:
        return Value(TYPE_BOOL, self.selected_value())


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    preview = BinDialog(name="内容", value=False, default=False, title="Bin file editer")
    preview.show()
    sys.exit(app.exec())
