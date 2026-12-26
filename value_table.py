"""右侧文件列表：整行条状高亮，像资源管理器「详细信息」视图。"""
from __future__ import annotations

from qt import ROLE_PATH, QtCore, QtGui, QtWidgets

SELECT_BG = QtGui.QColor(204, 232, 255)   # 选中整行：资源管理器那种浅蓝
HOVER_BG = QtGui.QColor(229, 241, 251)    # 悬停整行，比选中再淡一点
# 行距照资源管理器「详细信息」那种紧凑感：16px 图标上下各留 3px
ROW_HEIGHT = 22


class _RowDelegate(QtWidgets.QStyledItemDelegate):
    """把每一行画成一条：鼠标划过整行浅蓝，选中整行浅蓝，没有格子和焦点虚线框。

    选中 / 悬停只换背景色，不交给系统去画"深蓝反白"的选中态，
    这样图标也不会被系统重绘成选中态的变色调。
    """

    def __init__(self, table):
        super().__init__(table)
        self._table = table

    def sizeHint(self, option, index):
        """行高跟左边树对齐：两边一样宽裕，不是一边挤一边松。"""
        size = super().sizeHint(option, index)
        return QtCore.QSize(size.width(), max(ROW_HEIGHT, size.height()))

    def paint(self, painter, option, index):
        opt = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        selected = bool(opt.state & QtWidgets.QStyle.StateFlag.State_Selected)
        hovered = index.row() == self._table.hover_row

        if selected:
            painter.fillRect(opt.rect, SELECT_BG)
        elif hovered:
            painter.fillRect(opt.rect, HOVER_BG)

        # 背景已经自己画了，别再让样式铺一遍深色选中态
        opt.state &= ~QtWidgets.QStyle.StateFlag.State_HasFocus
        opt.state &= ~QtWidgets.QStyle.StateFlag.State_MouseOver
        if selected:
            opt.state &= ~QtWidgets.QStyle.StateFlag.State_Selected

        style = opt.widget.style() if opt.widget is not None else QtWidgets.QApplication.style()
        style.drawControl(
            QtWidgets.QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget
        )


class _NameDelegate(_RowDelegate):
    """名称列的就地改名：F2 / 新建时名字直接出现在这一行里，不弹窗。"""

    def createEditor(self, parent, option, index):
        editor = QtWidgets.QLineEdit(parent)
        editor.setFrame(False)
        return editor

    def setEditorData(self, editor, index):
        text = index.data(QtCore.Qt.ItemDataRole.EditRole) or ""
        editor.setText(str(text))
        editor.selectAll()

    def updateEditorGeometry(self, editor, option, index):
        # 名字连同前面的图标一起显示，编辑框从文字那里开始，别把图标盖掉
        rect = QtCore.QRect(option.rect)
        rect.setLeft(rect.left() + 26)
        editor.setGeometry(rect)

    def setModelData(self, editor, model, index):
        # 不直接写进表格：名字要交给主窗口去改文档
        path = index.data(ROLE_PATH)
        if path:
            self._table.renameRequested.emit(path, editor.text())


class FileListTable(QtWidgets.QTableWidget):
    """资源管理器「详细信息」那种条状列表：整行一条，不要一格一格的按钮块。"""

    renameRequested = QtCore.pyqtSignal(str, str)   # (路径, 新名字)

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
        # 表头有样式给的最小高度下限，不放开的话 22 会被顶回 23
        vheader.setMinimumSectionSize(ROW_HEIGHT)
        vheader.setDefaultSectionSize(ROW_HEIGHT)
        # 不让表头跟着选中行一起变成蓝色
        self.horizontalHeader().setHighlightSections(False)
        self.horizontalHeader().setSectionsClickable(False)
        self.setItemDelegate(_RowDelegate(self))
        # 名称列单独一套：外观照旧，但能就地改名
        self.setItemDelegateForColumn(0, _NameDelegate(self))

    def begin_rename(self, path: str) -> bool:
        """在列表里就地改名：找到这一行，让名字进入编辑状态。"""
        for row in range(self.rowCount()):
            cell = self.item(row, 0)
            if cell is None or cell.data(ROLE_PATH) != path:
                continue
            self.setCurrentCell(row, 0)
            self.scrollToItem(cell)
            cell.setFlags(cell.flags() | QtCore.Qt.ItemFlag.ItemIsEditable)
            QtCore.QTimer.singleShot(0, lambda: self.editItem(cell))
            return True
        return False

    def selected_color(self):
        return SELECT_BG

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
