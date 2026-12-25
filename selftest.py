"""--selftest：只跑格式核心与窗口几何，不需要 Qt。"""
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
    AuroraFormatError,
    Document,
    SchemaEntry,
    Value,
    dumps,
    loads,
    new_document,
)
from geometry import DEFAULT_WINDOW_SIZE, MAX_AREA_RATIO, SCREEN_MARGIN, initial_geometry

def run_selftest() -> int:
    failures: list[str] = []

    def check(condition, label):
        if not condition:
            failures.append(label)

    # 往返无损
    doc = new_document()
    text = dumps(doc)
    check(dumps(loads(text)) == text, "新建文档往返无损")
    check(loads(text).node("/Window").values["geometry"].data == (0, 0, 1280, 800), "rect 读回")

    # 所有类型
    doc = Document()
    node = doc.ensure_node("/Types")
    node.values["s"] = Value(TYPE_STR, 'has "q" and \\ back\n第二行')
    node.values["i"] = Value(TYPE_INT, -42)
    node.values["f"] = Value(TYPE_FLOAT, 1.5)
    node.values["b"] = Value(TYPE_BOOL, True)
    node.values["r"] = Value(TYPE_RECT, (0, 0, 1280, 800))
    node.values["ls"] = Value(TYPE_LIST_STR, ["file", "edit"])
    node.values["li"] = Value(TYPE_LIST_INT, [1, 2, 3])
    node.values["lf"] = Value(TYPE_LIST_FLOAT, [0.5, 2.0])
    node.values["empty"] = Value(TYPE_LIST_STR, [])
    back = loads(dumps(doc)).node("/Types")
    check(back.values["s"].data == 'has "q" and \\ back\n第二行', "str 转义往返")
    check(back.values["i"].data == -42, "int 往返")
    check(back.values["f"].data == 1.5, "float 往返")
    check(back.values["b"].data is True, "bool 往返")
    check(back.values["r"].data == (0, 0, 1280, 800), "rect 往返")
    check(back.values["ls"].data == ["file", "edit"], "list<str> 往返")
    check(back.values["li"].data == [1, 2, 3], "list<int> 往返")
    check(back.values["lf"].data == [0.5, 2.0], "list<float> 往返")
    check(back.values["empty"].data == [], "空列表往返")

    # 未知类型原样保留
    raw = '#Aurora-Tree 1\n\n@tree\n  Window\n    accent = color "#ff0000"\n'
    check(loads(raw).node("/Window").values["accent"].type == TYPE_RAW, "未知类型识别为 raw")
    check(dumps(loads(raw)) == raw, "未知类型原样写回")

    # schema
    doc = Document()
    doc.schema["/Window/geometry"] = SchemaEntry(TYPE_RECT, Value(TYPE_RECT, (0, 0, 800, 600)))
    doc.schema["/Window/Toolbar/items"] = SchemaEntry(TYPE_LIST_STR, Value(TYPE_LIST_STR, []))
    check(
        sorted(doc.apply_schema()) == ["/Window/Toolbar/items", "/Window/geometry"],
        "补齐默认值",
    )
    check(doc.apply_schema() == [], "补齐是幂等的")
    check(doc.node("/Window/Toolbar").values["items"].data == [], "完整路径建出中间节点")

    doc = Document()
    doc.ensure_node("/Window").values["geometry"] = Value(TYPE_STR, "oops")
    doc.schema["/Window/geometry"] = SchemaEntry(TYPE_RECT, None)
    issues = doc.validate()
    check(len(issues) == 1 and issues[0].is_error, "类型不符报错")
    check(new_document().validate() == [], "新文档校验干净")

    # 错误检测
    bad_cases = [
        ("@tree\n  A\n", "缺标识行"),
        ("#Aurora-Tree 99\n@tree\n", "版本过高"),
        ("#Aurora-Tree 1\n@tree\n\tA\n", "Tab 缩进"),
        ("#Aurora-Tree 1\n@tree\n A\n", "奇数缩进"),
        ("#Aurora-Tree 1\n@tree\n  A\n      B\n", "层级跳跃"),
        ("#Aurora-Tree 1\n@tree\n  A\n  A\n", "节点重名"),
        ("#Aurora-Tree 1\n@tree\n  A\n    v = int 1\n    v = int 2\n", "值重名"),
        ("#Aurora-Tree 1\n@tree\n  A\n    r = rect 1 2 3\n", "rect 参数不足"),
        ('#Aurora-Tree 1\n@tree\n  A\n    s = str "abc\n', "引号未闭合"),
        ("#Aurora-Tree 1\n@tree\n  /Window\n", "节点名带斜杠"),
    ]
    for source, label in bad_cases:
        try:
            loads(source)
        except AuroraFormatError:
            continue
        failures.append(f"应报错却通过了：{label}")

    # 窗口几何
    x, y, w, h = initial_geometry((0, 0, 2048, 1232))
    check((w, h) == DEFAULT_WINDOW_SIZE, "大屏用默认尺寸 1700×1018")
    check((x, y) == ((2048 - w) // 2, (1232 - h) // 2), "窗口居中")

    x, y, w, h = initial_geometry((0, 0, 1920, 1040))
    check(
        w == int(1920 * MAX_AREA_RATIO) and h == int(1040 * MAX_AREA_RATIO),
        "1920 屏按比例收窄不撑满",
    )
    check(x >= 0 and y >= 0, "收窄后不出界")

    x, y, w, h = initial_geometry((0, 0, 800, 600))
    check(w <= 800 - 2 * SCREEN_MARGIN and h <= 600 - 2 * SCREEN_MARGIN, "小屏不贴边")
    check(x >= 0 and y >= 0, "小屏不出界")

    if failures:
        print(f"自测失败 {len(failures)} 项：")
        for item in failures:
            print("  -", item)
        return 1
    print("自测通过：格式往返 / 类型 / schema / 错误检测 / 窗口几何 全部正常。")
    return 0
