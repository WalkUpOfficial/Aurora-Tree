"""左侧目录树：像资源管理器那样列文件夹 / 文件。

树里只写名字（完整路径放在提示里）、图标向系统要、默认全展开；
F2 / 新建时就地改名，双击数据文件交给主窗口打开内容。
"""
from __future__ import annotations

import os

from document import FILE_SUFFIX
from kinds import is_datafile
from qt import ROLE_NAME, ROLE_PATH, QtCore, QtGui, QtWidgets

SELECT_BG = QtGui.QColor(204, 232, 255)   # 选中行背景：资源管理器那种浅蓝
HOVER_BG = QtGui.QColor(229, 241, 251)    # 悬停行背景，比选中再淡一点
GUIDE_COLOR = QtGui.QColor(140, 140, 140)  # 注册表编辑器那种点线：层级引导线
ROW_HEIGHT = 22                            # 行高按资源管理器「详细信息」那种密度：紧凑但不挤


class _NameDelegate(QtWidgets.QStyledItemDelegate):
    """树里只显示名字，F2 / 新建时就地编辑的也是这个名字。

    自己画整行：选中 / 悬停只换背景，图标永远按 Normal 状态画，
    不会像系统默认那样被重绘成"选中态"的变色调图标。
    """

    def __init__(self, tree):
        super().__init__(tree)
        self._tree = tree

    def sizeHint(self, option, index):
        """行高按注册表编辑器的排布放大一档：不挤，也不至于松散。"""
        size = super().sizeHint(option, index)
        return QtCore.QSize(size.width(), max(ROW_HEIGHT, size.height()))

    def paint(self, painter, option, index):
        opt = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        rect = QtCore.QRect(opt.rect)
        selected = bool(opt.state & QtWidgets.QStyle.StateFlag.State_Selected)
        hovered = bool(opt.state & QtWidgets.QStyle.StateFlag.State_MouseOver)
        enabled = bool(opt.state & QtWidgets.QStyle.StateFlag.State_Enabled)

        painter.save()
        if selected or hovered:
            painter.fillRect(rect, SELECT_BG if selected else HOVER_BG)

        text_rect = QtCore.QRect(rect)
        icon = opt.icon
        if not icon.isNull():
            size = opt.decorationSize if opt.decorationSize.isValid() else QtCore.QSize(16, 16)
            icon_rect = QtCore.QRect(
                rect.left() + 2,
                rect.top() + (rect.height() - size.height()) // 2,
                size.width(),
                size.height(),
            )
            icon.paint(
                painter,
                icon_rect,
                QtCore.Qt.AlignmentFlag.AlignCenter,
                QtGui.QIcon.Mode.Normal,
                QtGui.QIcon.State.Off,
            )
            text_rect.setLeft(icon_rect.right() + 5)

        metrics = painter.fontMetrics()
        text = metrics.elidedText(
            opt.text, QtCore.Qt.TextElideMode.ElideMiddle, max(0, text_rect.width() - 4)
        )
        painter.setPen(opt.palette.color(
            QtGui.QPalette.ColorRole.WindowText if enabled
            else QtGui.QPalette.ColorRole.PlaceholderText
        ))
        painter.drawText(
            text_rect.adjusted(2, 0, -2, 0),
            int(QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft),
            text,
        )
        painter.restore()
    def setEditorData(self, editor, index):
        editor.setText(index.data(ROLE_NAME) or "")
        editor.selectAll()

    def updateEditorGeometry(self, editor, option, index):
        # 树里是长路径，编辑框别跟着拉那么宽，够写名字就行
        rect = QtCore.QRect(option.rect)
        rect.setWidth(min(rect.width(), 300))
        editor.setGeometry(rect)

    def setModelData(self, editor, model, index):
        # 不往 model 里写：否则完整路径会被裸名字覆盖，交给主窗口按名字重建
        self._tree.renameRequested.emit(index.data(ROLE_PATH), editor.text())


class FinderTree(QtWidgets.QTreeWidget):
    """左侧目录树。只负责画和交互，数据一变由外面重新喂一遍。"""

    pathSelected = QtCore.pyqtSignal(str)
    pathActivated = QtCore.pyqtSignal(str)         # 双击数据文件
    renameRequested = QtCore.pyqtSignal(str, str)  # (路径, 新名字)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._doc = None
        self._auto_expand = True
        self._loading = False
        self._provider = None
        self._icon_cache: dict[tuple[bool, str], object] = {}

        self.setHeaderHidden(True)
        self.setMinimumWidth(260)
        self.setIndentation(22)
        self.setUniformRowHeights(True)
        self.setTextElideMode(QtCore.Qt.TextElideMode.ElideMiddle)
        # 不给当前行画那圈虚线焦点框：选中只换背景
        self.setAllColumnsShowFocus(False)
        self.setMouseTracking(True)  # 悬停要能实时刷新整行背景
        self.setExpandsOnDoubleClick(True)
        # 双击是展开 / 打开，改名只走 F2 和新建，所以不让它随手进入编辑
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setItemDelegate(_NameDelegate(self))
        self.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)

        self.currentItemChanged.connect(self._on_current_changed)
        self.itemDoubleClicked.connect(self._on_double_clicked)

    # ---------------- 注册表编辑器那样的层级点线 ----------------

    def _depth(self, index) -> int:
        depth = 0
        parent = index.parent()
        while parent.isValid():
            depth += 1
            parent = parent.parent()
        return depth

    def drawBranches(self, painter, rect, index):
        """注册表编辑器那种观感：每层一根竖直点线，展开框仍旧交给系统画。

        点线是 regedit 的招牌；展开框不自绘三角形，而是用系统样式的
        PE_IndicatorBranch 画（只是把尺寸放到看得清的大小，高 DPI / 换主题都不失真）。
        """
        depth = self._depth(index)
        step = self.indentation()
        if depth:
            painter.save()
            pen = QtGui.QPen(GUIDE_COLOR)
            pen.setStyle(QtCore.Qt.PenStyle.DotLine)
            pen.setWidth(1)
            painter.setPen(pen)
            for level in range(depth):
                x = rect.left() + level * step + step // 2
                # 上下各多画 1 像素，行与行之间才接得上，不会断成一节一节
                painter.drawLine(x, rect.top() - 1, x, rect.bottom() + 1)
            painter.restore()

        item = self.itemFromIndex(index)
        if item is None or item.childCount() == 0:
            return  # 没有子项就不画展开框，跟注册表编辑器一致
        center_x = rect.left() + depth * step + step // 2
        center_y = rect.center().y()
        side = 14
        option = QtWidgets.QStyleOptionViewItem()
        option.initFrom(self)
        option.rect = QtCore.QRect(
            center_x - side // 2, center_y - side // 2, side, side
        )
        option.state |= QtWidgets.QStyle.StateFlag.State_Children
        if item.isExpanded():
            option.state |= QtWidgets.QStyle.StateFlag.State_Open
        else:
            option.state &= ~QtWidgets.QStyle.StateFlag.State_Open
        self.style().drawPrimitive(
            QtWidgets.QStyle.PrimitiveElement.PE_IndicatorBranch,
            option,
            painter,
            self,
        )

    # ---------------- 图标 ----------------

    def icon_for(self, name: str, is_folder: bool):
        """图标全部向系统要：文件夹用 Shell 文件夹图标，文件按后缀取系统关联图标。"""
        suffix = "" if is_folder else os.path.splitext(name)[1].lower()
        key = (is_folder, suffix)
        icon = self._icon_cache.get(key)
        if icon is None:
            if self._provider is None:
                self._provider = QtWidgets.QFileIconProvider()
            if is_folder:
                icon = self._provider.icon(QtWidgets.QFileIconProvider.IconType.Folder)
            else:
                icon = self._provider.icon(
                    QtCore.QFileInfo(f"file{suffix}" if suffix else "file")
                )
            self._icon_cache[key] = icon
        return icon

    # ---------------- 构建 ----------------

    @staticmethod
    def _root_label(doc) -> str:
        # 树顶就是这份存储的 root，不拿文件名当节点名（文件名看标题栏和右边路径）
        return "root"

    def set_auto_expand(self, flag: bool) -> None:
        self._auto_expand = bool(flag)

    def set_document(self, doc, current_path: str = "/") -> None:
        # 重建之前先记住哪些文件夹是展开的，重建完照着恢复，别把人家展开的收起来
        expanded = self._expanded_paths()
        self._doc = doc
        self._loading = True
        self.clear()
        root_item = QtWidgets.QTreeWidgetItem([self._root_label(doc)])
        root_item.setData(0, ROLE_PATH, "/")
        root_item.setData(0, ROLE_NAME, "")
        root_item.setIcon(0, self.icon_for("", True))
        root_item.setToolTip(0, "/")
        self.addTopLevelItem(root_item)
        self._add_children(root_item, doc.root)
        root_item.setExpanded(True)
        for item in self._iter_items():
            if item.data(0, ROLE_PATH) in expanded:
                item.setExpanded(True)

        target = self.find(current_path) or root_item
        self.setCurrentItem(target)
        self.scrollToItem(target)
        # 只把选中的这一层露出来：它的上级链展开，别的文件夹保持原样（没点过就不展开）
        parent = target.parent()
        while parent is not None:
            parent.setExpanded(True)
            parent = parent.parent()
        if self._auto_expand and target.childCount():
            target.setExpanded(True)
        self._loading = False

    def _add_children(self, parent_item, node) -> None:
        for child in node.children.values():
            # 像资源管理器那样，树里只写名字，完整路径放在提示里
            item = QtWidgets.QTreeWidgetItem([child.name])
            item.setData(0, ROLE_PATH, child.path)
            item.setData(0, ROLE_NAME, child.name)
            # 文件还是文件夹按名字 / 内容判断，不看有没有子节点：空文件夹也是文件夹
            item.setIcon(0, self.icon_for(child.name, not is_datafile(child)))
            item.setToolTip(0, child.path)
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsEditable)
            parent_item.addChild(item)
            self._add_children(item, child)

    def _iter_items(self):
        stack = [self.topLevelItem(index) for index in range(self.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            yield item
            stack.extend(item.child(index) for index in range(item.childCount()))

    def _expanded_paths(self) -> set[str]:
        return {
            item.data(0, ROLE_PATH)
            for item in self._iter_items()
            if item.isExpanded() and item.data(0, ROLE_PATH)
        }

    def find(self, path: str):
        stack = [self.topLevelItem(index) for index in range(self.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            if item.data(0, ROLE_PATH) == path:
                return item
            stack.extend(item.child(index) for index in range(item.childCount()))
        return None

    def current_path(self) -> str:
        item = self.currentItem()
        if item is None:
            return "/"
        return item.data(0, ROLE_PATH) or "/"

    def select_silently(self, item) -> None:
        """右键时只高亮这一行，不导航、也不顺手把文件夹展开。"""
        if item is None:
            return
        previous = self._loading
        self._loading = True
        try:
            self.setCurrentItem(item)
        finally:
            self._loading = previous

    def begin_rename(self, path: str) -> None:
        """像资源管理器那样：名字直接出现在列表里让你改，不弹对话框。"""
        item = self.find(path)
        if item is None:
            return
        # 折叠着的话先展开，不然编辑框落不到这个 item 上
        parent = item.parent()
        while parent is not None:
            parent.setExpanded(True)
            parent = parent.parent()
        self.setCurrentItem(item)
        self.scrollToItem(item)
        QtCore.QTimer.singleShot(0, lambda: self.editItem(item, 0))

    # ---------------- 交互 ----------------

    def _on_current_changed(self, current, _previous=None):
        if self._loading or current is None:
            return
        path = current.data(0, ROLE_PATH)
        if not path:
            return
        # 像资源管理器那样：点到哪一层，就把这一层和它的上级全部展开
        parent = current.parent()
        while parent is not None:
            parent.setExpanded(True)
            parent = parent.parent()
        node = self._doc.node(path) if self._doc is not None else None
        if node is not None and node.children:
            current.setExpanded(True)
        self.pathSelected.emit(path)

    def _on_double_clicked(self, item, _column=0):
        if self._doc is None or item is None:
            return
        node = self._doc.node(item.data(0, ROLE_PATH))
        if node is None or node.is_root or not is_datafile(node):
            return  # 文件夹交给默认的展开 / 折叠
        self.pathActivated.emit(node.path)
