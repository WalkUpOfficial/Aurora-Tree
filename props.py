"""节点属性窗与只读文本查看窗：都照资源管理器的样子来，不要花里胡哨。"""
from __future__ import annotations

import os

from document import Document, Node, node_bytes
from kinds import is_datafile, type_label_of_name
from qt import QtCore, QtGui, QtWidgets

PROPS_WIDTH = 420


def _human_size(size: int) -> str:
    if size < 1024:
        return f"{size} 字节"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB（{size:,} 字节）"
    return f"{size / (1024 * 1024):.1f} MB（{size:,} 字节）"


def _counts(node: Node) -> tuple[int, int]:
    """(子文件夹数, 文件数)，递归统计，跟资源管理器「包含」那一栏一致。"""
    folders = files = 0
    for child in node.children.values():
        if is_datafile(child):
            files += 1
        else:
            folders += 1
        sub_folders, sub_files = _counts(child)
        folders += sub_folders
        files += sub_files
    return folders, files


def _location(node: Node) -> str:
    parent = node.parent
    shown = "" if parent is None else parent.path.strip("/").replace("/", "\\")
    return "root\\" + shown if shown else "root"


class PropertiesDialog(QtWidgets.QDialog):
    """一个节点（文件夹 / 数据文件）的属性。"""

    def __init__(self, parent, doc: Document, node: Node):
        super().__init__(parent)
        self.setWindowTitle(f"{node.name or 'root'} 属性")
        self.setModal(True)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)

        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)

        icon = QtWidgets.QLabel()
        provider = QtWidgets.QFileIconProvider()
        icon_kind = (
            QtWidgets.QFileIconProvider.IconType.File
            if is_datafile(node)
            else QtWidgets.QFileIconProvider.IconType.Folder
        )
        icon.setPixmap(provider.icon(icon_kind).pixmap(32, 32))
        icon.setFixedWidth(40)
        icon.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
        grid.addWidget(icon, 0, 0, 2, 1)

        title = QtWidgets.QLabel(node.name or "root")
        title_font = title.font()
        title_font.setBold(True)
        title.setFont(title_font)
        title.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        grid.addWidget(title, 0, 1)

        kind = "文件夹" if not is_datafile(node) else type_label_of_name(node.name)
        grid.addWidget(QtWidgets.QLabel(kind), 1, 1)

        rows = [("位置：", _location(node))]
        if is_datafile(node):
            value = node.values.get("内容")
            rows.append(("内容：", value.display() if value is not None else "（空）"))
            rows.append(("大小：", _human_size(len(node_bytes(node)))))
        else:
            folders, files = _counts(node)
            rows.append(("包含：", f"{folders} 个文件夹、{files} 个文件"))
            rows.append(("大小：", _human_size(len(node_bytes(node)))))
        rows.append(("所在文档：", os.path.basename(doc.source) if doc.source else "未命名.atree"))

        grid_row = 2
        for label, text in rows:
            grid.addWidget(QtWidgets.QLabel(label), grid_row, 0, 1, 1)
            cell = QtWidgets.QLabel(str(text))
            cell.setWordWrap(True)
            cell.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(cell, grid_row, 1)
            grid_row += 1

        layout.addLayout(grid)
        layout.addStretch(1)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("确定")
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

        self.setMinimumWidth(PROPS_WIDTH)


class TextViewDialog(QtWidgets.QDialog):
    """「打开方式 → 文本查看」：只读看一个节点的 .atree 文本，不许改。"""

    def __init__(self, parent, title: str, text: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        view = QtWidgets.QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        view.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont))
        layout.addWidget(view)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Close).setText("关闭")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.resize(560, 420)


def show_properties(parent, doc: Document, node: Node) -> None:
    PropertiesDialog(parent, doc, node).exec()


def show_text_view(parent, title: str, text: str) -> None:
    TextViewDialog(parent, title, text).exec()
