# -*- coding: utf-8 -*-
"""中文字体加载：优先用项目内置开源字体（assets/fonts/wqy-microhei.ttc），
没有安装微软雅黑的电脑上中文也不会变方框；内置缺失时回退系统字体链。"""
import os
import pygame

_FONT_PATH = os.path.join('assets', 'fonts', 'wqy-microhei.ttc')
# 内置字体缺失时的系统字体回退链（雅黑→黑体→宋体→Linux常见中文字体）
_FALLBACKS = ('microsoftyahei', 'msyh', 'simhei', 'nsimsun', 'simsun',
              'dengxian', 'notosanscjksc', 'notosanscjk', 'wqymicrohei')
_FONTS = {}
_path = None


def _resolve():
    """找到可用的中文字体文件路径，只解析一次"""
    global _path
    if _path is None:
        if os.path.exists(_FONT_PATH):
            _path = _FONT_PATH
        else:
            for n in _FALLBACKS:
                p = pygame.font.match_font(n)
                if p:
                    _path = p
                    break
    return _path


def get_font(size, bold=False):
    """带缓存的字体创建：同字号同粗细只建一次 Font 对象"""
    key = (size, bold)
    if key not in _FONTS:
        p = _resolve()
        f = pygame.font.Font(p, size) if p else pygame.font.SysFont(
            ','.join(_FALLBACKS), size)
        f.set_bold(bold)          # Font(路径)没有bold参数，用伪粗体
        _FONTS[key] = f
    return _FONTS[key]
