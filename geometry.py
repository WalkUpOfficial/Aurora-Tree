"""窗口初始尺寸与居中：纯数学，不依赖 Qt。"""
from __future__ import annotations

DEFAULT_WINDOW_SIZE = (1700, 1018)
MIN_WINDOW_SIZE = (880, 540)
SCREEN_MARGIN = 24        # 窗口离工作区边缘至少留这么多
MAX_AREA_RATIO = 0.86     # 窗口最多占工作区这个比例，防止小屏被撑满


def fit_window_size(size, area_size, margin=SCREEN_MARGIN, max_ratio=MAX_AREA_RATIO):
    """把窗口尺寸压到当前工作区放得下的范围。"""
    limit_ratio_w = int(area_size[0] * max_ratio)
    limit_ratio_h = int(area_size[1] * max_ratio)
    limit_margin_w = max(1, area_size[0] - margin * 2)
    limit_margin_h = max(1, area_size[1] - margin * 2)
    width = min(size[0], limit_ratio_w, limit_margin_w)
    height = min(size[1], limit_ratio_h, limit_margin_h)
    return max(1, width), max(1, height)


def centered_position(area, size):
    """area 是 (x, y, w, h)，size 是 (w, h)，返回窗口左上角坐标。"""
    return (
        area[0] + (area[2] - size[0]) // 2,
        area[1] + (area[3] - size[1]) // 2,
    )


def initial_geometry(area):
    """给定工作区 (x, y, w, h)，算出初始窗口矩形 (x, y, w, h)。"""
    width, height = fit_window_size(DEFAULT_WINDOW_SIZE, (area[2], area[3]))
    x, y = centered_position(area, (width, height))
    return x, y, width, height
