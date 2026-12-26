#!/usr/bin/env python3
"""Aurora-Tree —— 树状结构的 GUI 数据存储编辑器。

用法：
    python Aurora-Tree.pyw                  启动界面
    python Aurora-Tree.pyw 文件.atree       打开指定文档
    python Aurora-Tree.pyw --selftest       只跑格式核心自测（不需要 Qt）

依赖：PyQt6（或 PySide6）。

代码按职责分成同一目录下的几个模块：
    document.py      格式核心：解析 / 生成 .atree（纯 Python，不依赖 Qt）
    geometry.py      默认尺寸与居中计算
    kinds.py         后缀 → 值类型 / 进制
    qt.py            Qt 绑定选择与公共常量
    finder.py        左侧目录树 FinderTree
    value_table.py   右侧「名称 / 类型 / 值」列表
    value_dialog.py  值编辑对话框
    menu.py          右键菜单（Windows 用原生 Win32 菜单）
    transfer.py      导入 / 导出真实文件结构
    window.py        主窗口，把上面这些串起来
    selftest.py      不需要 Qt 的自测
    version.py       版本号
"""

from __future__ import annotations

import sys

# 不生成 __pycache__：仓库目录保持干净（缓存只影响导入速度，删了也无所谓）
sys.dont_write_bytecode = True

if "--selftest" in sys.argv:
    # 自测不碰 Qt，所以别在它之前把界面模块导进来
    from selftest import run_selftest

    raise SystemExit(run_selftest())

from window import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
