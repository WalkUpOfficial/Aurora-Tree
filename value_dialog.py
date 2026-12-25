"""值编辑器：按类型给出不同输入控件，整数支持 0x / 0o / 0b 写法。"""
from __future__ import annotations

from document import (
    TYPE_BOOL,
    TYPE_FLOAT,
    TYPE_INT,
    TYPE_LIST_FLOAT,
    TYPE_LIST_INT,
    TYPE_LIST_STR,
    TYPE_RAW,
    TYPE_RECT,
    TYPE_STR,
    VALUE_TYPES,
    Value,
)
from kinds import int_text, parse_int_text
from qt import QtCore, QtGui, QtWidgets

class ValueDialog(QtWidgets.QDialog):
    """按类型给出不同输入控件的值编辑器。"""

    DIALOG_WIDTH = 460

    def __init__(
        self,
        parent=None,
        *,
        name: str = "",
        value: Value | None = None,
        base: int = 10,
        locked_kind: str | None = None,
    ):
        super().__init__(parent)
        self._result: Value | None = None
        self._base = base if base in (2, 8, 10, 16) else 10
        # 数据文件自己的类型是定死的：.bin 就是 True/False，.hex 就是十六进制整数，
        # 不能让用户在这里改成 long long 之类的东西
        self._locked_kind = locked_kind
        self.setWindowTitle("新建值" if value is None else "编辑值")
        self.setMinimumWidth(420)
        self.resize(460, 0)
        self._build_ui(name, value)

    def _build_ui(self, name: str, value: Value | None) -> None:
        self.name_edit = QtWidgets.QLineEdit(name)
        self.name_edit.setPlaceholderText("值的名字，例如 geometry")
        if value is not None:
            self.name_edit.setEnabled(False)

        self.type_box = QtWidgets.QComboBox()
        for value_type in VALUE_TYPES:
            self.type_box.addItem(value_type, value_type)
        self.type_box.addItem("raw（未知类型，只读保留）", TYPE_RAW)
        self.pages: dict[str, QtWidgets.QWidget] = {}
        self.stack = QtWidgets.QStackedWidget()
        # 宽度别跟着最宽的那一页走（多行文本框的建议宽度很大），统一由对话框定
        self.stack.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed
        )

        self.str_edit = QtWidgets.QPlainTextEdit()
        self.str_edit.setPlaceholderText("字符串内容，可多行；导出时自动转义")
        self.str_edit.setFixedHeight(130)
        self._add_page(TYPE_STR, self.str_edit)

        self.int_edit = QtWidgets.QLineEdit("0")
        self.int_edit.setValidator(
            QtGui.QRegularExpressionValidator(QtCore.QRegularExpression(self._int_pattern()))
        )
        self.int_edit.setPlaceholderText(self._int_hint())
        self._add_page(TYPE_INT, self.int_edit)

        self.float_edit = QtWidgets.QLineEdit("0")
        self.float_edit.setValidator(
            QtGui.QRegularExpressionValidator(
                QtCore.QRegularExpression(r"-?[0-9]*\.?[0-9]*([eE][-+]?[0-9]*)?")
            )
        )
        self._add_page(TYPE_FLOAT, self.float_edit)

        self.bool_box = QtWidgets.QComboBox()
        self.bool_box.addItem("True（1）", True)
        self.bool_box.addItem("False（0）", False)
        bool_page = QtWidgets.QWidget()
        bool_row = QtWidgets.QHBoxLayout(bool_page)
        bool_row.addWidget(self.bool_box)
        bool_row.addStretch(1)
        self._add_page(TYPE_BOOL, bool_page)

        rect_page = QtWidgets.QWidget()
        rect_layout = QtWidgets.QHBoxLayout(rect_page)
        rect_layout.setContentsMargins(0, 0, 0, 0)
        self.rect_spins: list[QtWidgets.QSpinBox] = []
        for label in ("x", "y", "w", "h"):
            rect_layout.addWidget(QtWidgets.QLabel(label))
            spin = QtWidgets.QSpinBox()
            spin.setRange(-10_000_000, 10_000_000)
            rect_layout.addWidget(spin, 1)
            self.rect_spins.append(spin)
        self._add_page(TYPE_RECT, rect_page)

        self.list_str_edit = QtWidgets.QPlainTextEdit()
        self.list_str_edit.setPlaceholderText("每行一项，例如：\nfile\nedit\nview")
        self.list_str_edit.setFixedHeight(130)
        self._add_page(TYPE_LIST_STR, self.list_str_edit)

        self.list_int_edit = QtWidgets.QPlainTextEdit()
        self.list_int_edit.setPlaceholderText("每行一个整数")
        self.list_int_edit.setFixedHeight(130)
        self._add_page(TYPE_LIST_INT, self.list_int_edit)

        self.list_float_edit = QtWidgets.QPlainTextEdit()
        self.list_float_edit.setPlaceholderText("每行一个浮点数")
        self.list_float_edit.setFixedHeight(130)
        self._add_page(TYPE_LIST_FLOAT, self.list_float_edit)

        self.raw_edit = QtWidgets.QLineEdit()
        self.raw_edit.setEnabled(False)
        self.raw_edit.setPlaceholderText("未知类型的内容，原样保留")
        self._add_page(TYPE_RAW, self.raw_edit)

        form = QtWidgets.QFormLayout()
        form.addRow("名称", self.name_edit)
        type_label = QtWidgets.QLabel("类型")
        form.addRow(type_label, self.type_box)
        form.addRow("值", self.stack)

        # 数据文件的类型是文件本身决定的，不在这里选：直接把类型那一行收起来
        forced_type = {
            "bool": TYPE_BOOL,
            "int": TYPE_INT,
            "text": TYPE_STR,
        }.get(self._locked_kind or "")
        if forced_type is not None:
            index = self.type_box.findData(forced_type)
            if index >= 0:
                self.type_box.setCurrentIndex(index)
            self.type_box.setEnabled(False)
            self.type_box.setVisible(False)
            type_label.setVisible(False)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("确定")
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.type_box.currentIndexChanged.connect(self._sync_page)
        if value is not None:
            self._load(value)
        self._sync_page()
        self._fit_to_page()
    def _add_page(self, value_type: str, widget: QtWidgets.QWidget) -> None:
        self.pages[value_type] = widget
        self.stack.addWidget(widget)

    def _int_pattern(self) -> str:
        """每种进制只放行它自己的数字：二进制就是 0/1，别让人敲 a-f。"""
        return {
            2: r"-?(0[bB])?[01_]*",
            8: r"-?(0[oO])?[0-7_]*",
            16: r"-?(0[xX])?[0-9a-fA-F_]*",
        }.get(self._base, r"-?[0-9_]*")

    def _int_hint(self) -> str:
        return {
            16: "十六进制整数，例如 0xFF",
            8: "八进制整数，例如 0o755",
            2: "二进制整数，只有 0 和 1，例如 0b1010",
        }.get(self._base, "十进制整数")

    def _coerce(self, value: Value) -> Value:
        """老文件里可能跟后缀对不上（比如 .bin 存过 int 0），按文件类型纠一下。"""
        if self._locked_kind == "bool":
            data = value.data
            if isinstance(data, str):
                return Value(TYPE_BOOL, data.strip().lower() in ("1", "true", "yes", "on"))
            return Value(TYPE_BOOL, bool(data))
        if self._locked_kind == "int":
            try:
                return Value(TYPE_INT, int(value.data))
            except (TypeError, ValueError):
                try:
                    return Value(TYPE_INT, parse_int_text(str(value.data)))
                except (TypeError, ValueError):
                    return Value(TYPE_INT, 0)
        return Value(TYPE_STR, "" if value.data is None else str(value.data))

    def _load(self, value: Value) -> None:
        if self._locked_kind is not None:
            value = self._coerce(value)
        index = self.type_box.findData(value.type)
        if index < 0:
            index = self.type_box.findData(TYPE_STR)
        self.type_box.setCurrentIndex(index)
        try:
            if value.type == TYPE_STR:
                self.str_edit.setPlainText(str(value.data))
            elif value.type == TYPE_INT:
                self.int_edit.setText(int_text(int(value.data), self._base))
            elif value.type == TYPE_FLOAT:
                self.float_edit.setText(str(value.data))
            elif value.type == TYPE_BOOL:
                self.bool_box.setCurrentIndex(0 if bool(value.data) else 1)
            elif value.type == TYPE_RECT:
                for spin, item in zip(self.rect_spins, value.data):
                    spin.setValue(int(item))
            elif value.type == TYPE_LIST_STR:
                self.list_str_edit.setPlainText("\n".join(str(item) for item in value.data))
            elif value.type == TYPE_LIST_INT:
                self.list_int_edit.setPlainText("\n".join(str(item) for item in value.data))
            elif value.type == TYPE_LIST_FLOAT:
                self.list_float_edit.setPlainText("\n".join(str(item) for item in value.data))
            elif value.type == TYPE_RAW:
                self.raw_edit.setText(str(value.data))
        except (TypeError, ValueError):
            pass

    def _sync_page(self, *_args) -> None:
        widget = self.pages.get(self.current_type())
        if widget is not None:
            self.stack.setCurrentWidget(widget)
        self._fit_to_page()

    def _fit_to_page(self) -> None:
        """对话框只按当前页的高度长，不被别的页（多行文本框那种）撑成一个大方块。"""
        widget = self.stack.currentWidget()
        if widget is None:
            return
        self.stack.setFixedHeight(max(26, widget.sizeHint().height()))
        if self.layout() is not None:
            self.layout().activate()
        self.resize(self.DIALOG_WIDTH, self.sizeHint().height())

    def current_type(self) -> str:
        return self.type_box.currentData()

    def value_name(self) -> str:
        return self.name_edit.text().strip()

    def result_value(self) -> Value:
        value_type = self.current_type()
        if value_type == TYPE_STR:
            return Value(value_type, self.str_edit.toPlainText())
        if value_type == TYPE_INT:
            text = self.int_edit.text().strip()
            if not text or text == "-":
                raise ValueError("整数不能为空")
            return Value(value_type, parse_int_text(text))
        if value_type == TYPE_FLOAT:
            text = self.float_edit.text().strip()
            if not text or text in ("-", ".", "-."):
                raise ValueError("浮点数不能为空")
            return Value(value_type, float(text))
        if value_type == TYPE_BOOL:
            return Value(value_type, bool(self.bool_box.currentData()))
        if value_type == TYPE_RECT:
            return Value(value_type, tuple(spin.value() for spin in self.rect_spins))
        if value_type == TYPE_LIST_STR:
            items = [line.strip() for line in self.list_str_edit.toPlainText().splitlines()]
            return Value(value_type, [item for item in items if item])
        if value_type == TYPE_LIST_INT:
            return Value(value_type, self._parse_lines(self.list_int_edit, int))
        if value_type == TYPE_LIST_FLOAT:
            return Value(value_type, self._parse_lines(self.list_float_edit, float))
        return Value(TYPE_RAW, self.raw_edit.text())

    @staticmethod
    def _parse_lines(editor: QtWidgets.QPlainTextEdit, caster) -> list:
        items = []
        for number, line in enumerate(editor.toPlainText().splitlines(), start=1):
            text = line.strip()
            if not text:
                continue
            try:
                items.append(caster(text))
            except ValueError:
                raise ValueError(f"第 {number} 行“{text}”不是合法数字") from None
        return items

    def accept(self) -> None:
        try:
            self._result = self.result_value()
        except ValueError as error:
            QtWidgets.QMessageBox.warning(self, "输入有误", str(error))
            return
        super().accept()

    @property
    def value(self) -> Value | None:
        return self._result
