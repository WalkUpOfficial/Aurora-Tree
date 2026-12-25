"""右侧文件列表：整行条状高亮，像资源管理器「详细信息」视图。"""
from __future__ import annotations

from qt import QtCore, QtWidgets

class _RowDelegate(QtWidgets.QStyledItemDelegate):
    """把每一行画成一条：鼠标划过整行浅蓝，选中整行蓝，没有格子和焦点虚线框。"""

    def __init__(self, table):
        super().__init__(table)
        self._table = table

    def paint(self, painter, option, index):
        opt = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.state &= ~QtWidgets.QStyle.StateFlag.State_HasFocus
        selected = bool(opt.state & QtWidgets.QStyle.StateFlag.State_Selected)
        if not selected and index.row() == self._table.hover_row:
            painter.fillRect(opt.rect, self._table.hover_color())
        opt.state &= ~QtWidgets.QStyle.StateFlag.State_MouseOver
        style = opt.widget.style() if opt.widget is not None else QtWidgets.QApplication.style()
        style.drawControl(
            QtWidgets.QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget
        )



class FileListTable(QtWidgets.QTableWidget):
    """资源管理器「详细信息」那种条状列表：整行一条，不要一格一格的按钮块。"""

    def __init__(self, rows: int, columns: int, parent=None):
        super().__init__(rows, columns, parent)
        self.hover_row = -1
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        vheader = self.verticalHeader()
        vheader.setVisible(False)
        vheader.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Fixed)
        vheader.setDefaultSectionSize(self.fontMetrics().height() + 8)
        self.setItemDelegate(_RowDelegate(self))

    def hover_color(self):
        color = self.palette().highlight().color()
        color.setAlpha(40)
        return color

    def mouseMoveEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        row = index.row() if index.isValid() else -1
        if row != self.hover_row:
            self.hover_row = row
            self.viewport().update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self.hover_row != -1:
            self.hover_row = -1
            self.viewport().update()
        super().leaveEvent(event)
