# -*- coding: utf-8 -*-
"""方向输入跟踪：解决"按住W再按S"的冲突 —— 以最后按下的键为准。
原理：水平和垂直各维护一个"按下顺序栈"，栈顶=最新按下的键；
松开键时从栈中移除，自动回退到仍按住的较早按键。
"""


class DirectionInput:
    def __init__(self, keys=None, *, arrow_aliases=True):
        import pygame
        keys = keys or {}
        self.h_map = {keys.get('left', pygame.K_a): -1}
        self.v_map = {keys.get('up', pygame.K_w): -1}
        if arrow_aliases:
            self.h_map[pygame.K_LEFT] = self.v_map[pygame.K_UP] = -1
        self.h_map[keys.get('right', pygame.K_d)] = 1
        self.v_map[keys.get('down', pygame.K_s)] = 1
        if arrow_aliases:
            self.h_map[pygame.K_RIGHT] = self.v_map[pygame.K_DOWN] = 1
        self.h_stack = []    # 水平键按下顺序（新的在尾部）
        self.v_stack = []

    def key_down(self, key):
        """按键按下：从栈中删掉旧位置再入栈（系统键盘重复触发的KEYDOWN也能正确置顶）"""
        if key in self.h_map:
            if key in self.h_stack:
                self.h_stack.remove(key)
            self.h_stack.append(key)
        elif key in self.v_map:
            if key in self.v_stack:
                self.v_stack.remove(key)
            self.v_stack.append(key)

    def key_up(self, key):
        """按键松开：移出栈"""
        if key in self.h_stack:
            self.h_stack.remove(key)
        if key in self.v_stack:
            self.v_stack.remove(key)

    def clear(self):
        self.h_stack.clear()
        self.v_stack.clear()

    def direction(self):
        """当前方向 (dx, dy)：各取栈顶（最后按下的），栈空为0"""
        dx = self.h_map[self.h_stack[-1]] if self.h_stack else 0
        dy = self.v_map[self.v_stack[-1]] if self.v_stack else 0
        return dx, dy
