# -*- coding: utf-8 -*-
"""游戏设置：键位映射 + 画面亮度，持久化到 data/settings.json
全局单例 settings，菜单设置界面写入，主游戏循环读取。
"""
import json
import os
import pygame

PATH = 'data/settings.json'

# 可改键位及其中文标签（技能1-4固定数字键，不改）
KEY_LABELS = {
    'up': '移动 上', 'down': '移动 下', 'left': '移动 左', 'right': '移动 右',
    'attack': '攻击', 'bag': '背包', 'skill': '技能面板',
}
DEFAULT_KEYS = {
    'up': pygame.K_w, 'down': pygame.K_s, 'left': pygame.K_a, 'right': pygame.K_d,
    'attack': pygame.K_j, 'bag': pygame.K_b, 'skill': pygame.K_k,
}
BRIGHT_MIN, BRIGHT_MAX = 0.5, 1.5


class Settings:
    def __init__(self):
        self.keys = dict(DEFAULT_KEYS)
        self.brightness = 1.0
        self.endpoint = None
        self._ov = None          # 亮度叠加层缓存 (alpha, surface)
        self.load()

    def load(self):
        try:
            with open(PATH, encoding='utf-8') as f:
                d = json.load(f)
            endpoint = d.get('endpoint')
            if isinstance(endpoint, str):
                self.endpoint = endpoint
            for k, v in d.get('keys', {}).items():
                if k in self.keys:
                    self.keys[k] = int(v)
            self.brightness = min(BRIGHT_MAX, max(BRIGHT_MIN,
                                                  float(d.get('brightness', 1.0))))
        except (OSError, ValueError):
            pass                       # 首次运行无文件/内容损坏 → 用默认值

    def save(self):
        try:
            os.makedirs('data', exist_ok=True)
            with open(PATH, 'w', encoding='utf-8') as f:
                json.dump({'keys': self.keys, 'brightness': self.brightness,
                           'endpoint': self.endpoint}, f)
        except OSError:
            pass

    def reset(self):
        self.keys = dict(DEFAULT_KEYS)
        self.brightness = 1.0
        self.save()

    def key_name(self, key):
        """pygame键码 → 展示名：单字符大写，特殊键首字母大写（up→Up）"""
        n = pygame.key.name(key)
        return n.upper() if len(n) == 1 else n.capitalize()

    def apply_brightness(self, screen):
        """游戏画面亮度：<1 加黑色遮罩，>1 加白色提亮（按(暗/亮,alpha)缓存叠加层）"""
        b = self.brightness
        if 0.999 < b < 1.001:
            return
        dark = b < 1
        alpha = int((1 - b) * 200) if dark else int((b - 1) * 110)
        key = (dark, alpha, screen.get_size())
        if self._ov is None or self._ov[0] != key:
            ov = pygame.Surface(screen.get_size())
            ov.fill((0, 0, 0) if dark else (255, 255, 240))
            ov.set_alpha(alpha)
            self._ov = (key, ov)
        screen.blit(self._ov[1], (0, 0))


settings = Settings()
