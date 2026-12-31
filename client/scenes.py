# -*- coding: utf-8 -*-
"""游戏前场景：登录/注册 → 主菜单 → 选择职业（pygame 自绘）
流畅优化：文字/按钮/背景全部预渲染缓存，每帧只 blit 贴图 + 更新粒子动画。
账号走 SQLite accounts 表（盐值哈希存密码），内置测试账号 test/123456。
"""
import math
import os
import random
import pygame
import ctypes

from client.animator import ASSETS
from client.settings import settings, KEY_LABELS, BRIGHT_MIN, BRIGHT_MAX
from core import db

VIEW_W, VIEW_H = 800, 600
TXT = (235, 235, 235)
HINT = (148, 150, 165)
ACCENT = (110, 150, 220)

CLASSES = [('knight', '剑士'), ('mage', '法师'), ('archer', '弓手'), ('priest', '牧师')]

# 选职业卡片布局（模块级常量，测试脚本复用）
CARD_W, CARD_H, CARD_GAP = 130, 170, 22
CARD_X0 = (VIEW_W - (CARD_W * 4 + CARD_GAP * 3)) // 2
CARD_Y = 88
CARDS = [pygame.Rect(CARD_X0 + i * (CARD_W + CARD_GAP), CARD_Y, CARD_W, CARD_H)
         for i in range(4)]
INFO_PANEL = pygame.Rect(90, 288, 620, 148)    # 底部职业信息面板

# 职业简介（选中后展示在信息面板左侧）
CLASS_DESC = {
    'knight': '近战的勇者，拥有强大的生存能力。',
    'mage': '远程的法师，脆弱但爆发伤害极高。',
    'archer': '灵活的游侠，擅长远程持续输出。',
    'priest': '队伍的守护者，能治疗与增益队友。',
}

# ---------- Windows 输入法控制 ----------
# 中文输入法会截获字母键（拼拼音），导致密码框和游戏内 WASD 失灵。
_saved_himc = None       # 原输入法上下文，用于恢复


def set_ime(enabled):
    """True=启用输入法（输中文），False=禁用（密码框/游戏画面）"""
    global _saved_himc
    try:
        hwnd = pygame.display.get_wm_info().get('window')
        if not hwnd:
            return
        imm = ctypes.windll.imm32
        h = ctypes.c_void_p(hwnd)
        if enabled and _saved_himc is not None:
            imm.ImmAssociateContext(h, _saved_himc)
            _saved_himc = None
        elif not enabled and _saved_himc is None:
            _saved_himc = ctypes.c_void_p(imm.ImmAssociateContext(h, None))
    except Exception:
        pass   # 非Windows或无句柄时跳过


# ---------- 资源缓存工具 ----------
from client.fonts import get_font    # 内置开源中文字体，无系统字体依赖


_BG = None


def bg_surface():
    """全屏渐变背景，只生成一次"""
    global _BG
    if _BG is None:
        s = pygame.Surface((VIEW_W, VIEW_H)).convert()
        top, bot = (26, 30, 46), (10, 12, 20)
        for y in range(VIEW_H):
            t = y / VIEW_H
            c = [int(a + (b - a) * t) for a, b in zip(top, bot)]
            pygame.draw.line(s, c, (0, y), (VIEW_W, y))
        _BG = s
    return _BG


_LOGIN_BG = None


def _load_bg(path):
    """背景图通用加载：smoothscale到窗口大小，失败回退渐变"""
    try:
        img = pygame.image.load(path).convert()
        return pygame.transform.smoothscale(img, (VIEW_W, VIEW_H))
    except Exception:
        return bg_surface()


def login_bg_surface():
    """像素夜景背景图（assets/login_bg.jpg），加载失败回退渐变背景"""
    global _LOGIN_BG
    if _LOGIN_BG is None:
        _LOGIN_BG = _load_bg('assets/login_bg.jpg')
    return _LOGIN_BG


_MENU_BG = None


def menu_bg_surface():
    """像素白天王国背景图（assets/menu_bg.jpg）"""
    global _MENU_BG
    if _MENU_BG is None:
        _MENU_BG = _load_bg('assets/menu_bg.jpg')
    return _MENU_BG


class Particles:
    """漂浮粒子：预渲染3种光点贴图，每帧只更新坐标+blit（开销极低）"""

    def __init__(self, n=34, color=ACCENT):
        self.dots = []
        for r, a in ((2, 50), (3, 40), (4, 30)):
            d = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
            pygame.draw.circle(d, (*color, a), (r, r), r)
            self.dots.append(d)
        self.ps = [[random.uniform(0, VIEW_W), random.uniform(0, VIEW_H),
                    random.randrange(3), random.uniform(12, 30),
                    random.uniform(0, 6.28)] for _ in range(n)]

    def draw(self, screen, t, dt):
        for p in self.ps:
            p[1] -= p[3] * dt                 # 缓慢上浮
            if p[1] < -8:
                p[1] = VIEW_H + 8
                p[0] = random.uniform(0, VIEW_W)
            x = p[0] + math.sin(t * 0.7 + p[4]) * 14   # 左右轻摆
            screen.blit(self.dots[p[2]], (x, p[1]))


class Button:
    """按钮：普通/悬浮两种贴图预渲染，每帧按鼠标位置选一张 blit
    style='gold' 为金色渐变按钮（登录面板用），默认石板蓝"""

    def __init__(self, rect, text, size=24, accent=ACCENT, style='slate', icon=None):
        self.rect = pygame.Rect(rect)
        self.icon = icon
        f = get_font(size, bold=True)
        self.surfs = []
        if style == 'gold':
            # 每项=(渐变顶, 渐变底, 边框)：普通 / 悬浮；文字统一深棕
            themes = (((255, 226, 138), (210, 150, 52), (96, 60, 14)),
                      ((255, 240, 176), (240, 184, 86), (80, 50, 10)))
            fgc = (96, 62, 14)
        else:
            themes = (((60, 68, 88), (60, 68, 88), (95, 110, 140)),
                      ((120, 150, 200), (120, 150, 200), (170, 200, 250)))
            fgc = TXT
        for gtop, gbot, borc in themes:
            s = pygame.Surface(self.rect.size, pygame.SRCALPHA)
            h = self.rect.h
            for y in range(h):                     # 垂直渐变填充
                t = y / h
                c = [int(a + (b - a) * t) for a, b in zip(gtop, gbot)]
                pygame.draw.line(s, c, (0, y), (self.rect.w, y))
            # 圆角裁切：圆角外像素乘0变透明，去掉多余方角
            mask = pygame.Surface(self.rect.size, pygame.SRCALPHA)
            pygame.draw.rect(mask, (255, 255, 255, 255),
                             mask.get_rect(), border_radius=12)
            s.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            pygame.draw.rect(s, borc, s.get_rect(), 2, border_radius=12)
            ts = f.render(text, True, fgc)
            if icon:                           # 图标+文字作为整体居中，间距8px
                total = ts.get_width() + 28
                x0 = (self.rect.w - total) // 2
                ic = (96, 62, 14) if style == 'gold' else (205, 215, 238)
                _draw_btn_icon(s, icon, x0 + 10, self.rect.h // 2, ic)
                s.blit(ts, (x0 + 24, (self.rect.h - ts.get_height()) // 2))
            else:
                s.blit(ts, ts.get_rect(center=s.get_rect().center))
            self.surfs.append(s)
        self.hover = False

    def draw(self, screen, mouse):
        self.hover = self.rect.collidepoint(mouse)
        screen.blit(self.surfs[1 if self.hover else 0], self.rect)

    def hit(self, pos):
        return self.rect.collidepoint(pos)


def _draw_btn_icon(s, kind, cx, cy, c):
    """按钮左侧像素小图标：play=三角 / gear=齿轮 / exit=出门箭头"""
    if kind == 'play':
        pygame.draw.polygon(s, c, [(cx - 5, cy - 8), (cx - 5, cy + 8), (cx + 9, cy)])
    elif kind == 'gear':
        for ang in range(0, 360, 45):          # 8根辐条当齿轮
            a = math.radians(ang)
            pygame.draw.line(s, c,
                             (cx + math.cos(a) * 3, cy + math.sin(a) * 3),
                             (cx + math.cos(a) * 11, cy + math.sin(a) * 11), 3)
        pygame.draw.circle(s, c, (cx, cy), 8, 3)
    elif kind == 'exit':
        pygame.draw.rect(s, c, (cx - 6, cy - 8, 12, 16), 2)      # 门框
        pygame.draw.line(s, c, (cx - 12, cy), (cx + 1, cy), 2)   # 箭杆
        pygame.draw.lines(s, c, False,
                          [(cx - 9, cy - 3), (cx - 12, cy), (cx - 9, cy + 3)], 2)


def _gold_title(text, size):
    """金色大标题：深色描边 + 上半高光，预渲染成Surface"""
    f = get_font(size, bold=True)
    base = f.render(text, True, (255, 214, 92))
    hi = f.render(text, True, (255, 244, 196))
    dark = f.render(text, True, (58, 40, 12))
    s = pygame.Surface((base.get_width() + 8, base.get_height() + 8), pygame.SRCALPHA)
    for dx in (-2, 0, 2):                      # 8方向偏移描边
        for dy in (-2, 0, 2):
            if dx or dy:
                s.blit(dark, (4 + dx, 4 + dy))
    s.blit(base, (4, 4))
    s.blit(hi, (4, 4), area=pygame.Rect(0, 0, base.get_width(),
                                        base.get_height() // 2))  # 顶部高光
    return s


class TextBox:
    """文本输入框：点击/Tab 激活；文字缓存Surface，只在内容变化时重渲染
    支持左侧像素小图标 + 空内容时的灰色占位提示"""

    def __init__(self, x, y, w, h, label='', mask=False, ime_off=False,
                 placeholder='', icon=None):
        self.rect = pygame.Rect(x, y, w, h)
        self.label = label
        self.text = ''
        self.active = False
        self.mask = mask          # 密码模式：显示 ***
        self.ime_off = ime_off    # 激活时禁输入法（密码框用）
        self.placeholder = placeholder
        self.icon = icon
        self._tsurf = None        # 文字贴图缓存
        self._tkey = None         # 上次渲染时的内容
        self._psurf = None        # 占位文字贴图缓存

    def set_active(self, on):
        self.active = on
        if self.ime_off:
            set_ime(not on)       # 密码框激活→禁输入法；失活→恢复

    def _text_surf(self, font):
        show = '*' * len(self.text) if self.mask else self.text
        if show != self._tkey:                    # 内容没变就用缓存
            self._tsurf = font.render(show, True, TXT)
            self._tkey = show
        return self._tsurf

    def draw(self, screen, font, lfont):
        r = self.rect
        pygame.draw.rect(screen, (30, 36, 56), r, border_radius=8)
        pygame.draw.rect(screen, ACCENT if self.active else (86, 96, 120),
                         r, 2 if self.active else 1, border_radius=8)
        tx = r.x + 12                       # 文字起始x（有图标时右移）
        if self.icon:
            _build_icons()
            screen.blit(ICONS[self.icon], (r.x + 11, r.y + (r.h - 20) // 2))
            tx = r.x + 40
        if self.text:
            ts = self._text_surf(font)
            screen.blit(ts, (tx, r.y + (r.h - ts.get_height()) // 2))
        elif not self.active:                 # 未激活才显示灰色占位提示
            if self._psurf is None:
                self._psurf = font.render(self.placeholder, True, (122, 130, 152))
            screen.blit(self._psurf,
                        (tx, r.y + (r.h - self._psurf.get_height()) // 2))
        if self.active and int(pygame.time.get_ticks() / 500) % 2:   # 光标闪烁
            cw = tx + (ts.get_width() if self.text else 0)   # 空内容时贴最前
            pygame.draw.line(screen, TXT, (cw, r.y + 10), (cw, r.y + r.h - 10), 2)

    def handle_key(self, e):
        """处理按键，返回是否消费；只收可打印字符"""
        if not self.active:
            return False
        if e.key == pygame.K_BACKSPACE:
            self.text = self.text[:-1]
            return True
        if e.unicode and e.unicode.isprintable():
            self.text += e.unicode
            return True
        return False


ICONS = {}


def _build_icons():
    """登录面板小图标：人像 / 锁，懒构建一次"""
    if ICONS:
        return
    c = (142, 152, 178)
    s = pygame.Surface((20, 20), pygame.SRCALPHA)
    pygame.draw.circle(s, c, (10, 6), 4)              # 头
    pygame.draw.ellipse(s, c, (3, 12, 14, 8))         # 肩
    ICONS['user'] = s
    s = pygame.Surface((20, 20), pygame.SRCALPHA)
    pygame.draw.circle(s, c, (10, 8), 4, 2)           # 锁环
    pygame.draw.rect(s, c, (4, 10, 12, 8), border_radius=2)   # 锁体
    pygame.draw.rect(s, (30, 36, 56), (9, 13, 2, 3))  # 锁孔
    ICONS['lock'] = s


class Checkbox:
    """勾选框：金色边框小方框 + 对勾 + 右侧标签"""

    def __init__(self, x, y, label, checked=False):
        self.rect = pygame.Rect(x, y, 20, 20)
        self.label = label
        self.checked = checked

    def hit(self, pos):
        # 命中区扩大到标签文字范围
        return pygame.Rect(self.rect.x, self.rect.y - 4, 140, 28).collidepoint(pos)

    def draw(self, screen):
        r = self.rect
        pygame.draw.rect(screen, (26, 32, 52), r, border_radius=5)
        pygame.draw.rect(screen, (238, 198, 92), r, 2, border_radius=5)
        if self.checked:
            pygame.draw.lines(screen, (255, 226, 120), False,
                              [(r.x + 4, r.y + 11), (r.x + 9, r.y + 16),
                               (r.x + 17, r.y + 4)], 3)
        screen.blit(get_font(17).render(self.label, True, TXT),
                    (r.right + 8, r.y - 1))


# 登录面板区域与标题栏贴图缓存
PANEL = pygame.Rect(200, 118, 400, 344)
_PANEL_CACHE = {}


def _draw_panel(screen, title, rect=PANEL):
    """深色圆角面板：暗色描边 + 内侧亮线 + 标题栏 + 金色菱形装饰（按尺寸缓存）"""
    s = _PANEL_CACHE.get((title, rect.w, rect.h))
    if s is None:
        s = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(s, (36, 44, 72, 236), s.get_rect(), border_radius=12)
        pygame.draw.rect(s, (15, 19, 34), s.get_rect(), 3, border_radius=12)
        pygame.draw.rect(s, (118, 136, 188),
                         s.get_rect().inflate(-8, -8), 1, border_radius=9)
        bar = pygame.Rect(8, 8, rect.w - 16, 48)
        pygame.draw.rect(s, (24, 30, 54, 220), bar, border_radius=8)
        ts = get_font(26, bold=True).render(title, True, (255, 214, 110))
        cx, cy = rect.w // 2, bar.centery
        s.blit(ts, (cx - ts.get_width() // 2, cy - ts.get_height() // 2))
        for side in (-1, 1):                   # 标题两侧金色菱形
            d = cx + side * (ts.get_width() // 2 + 24)
            pygame.draw.polygon(s, (255, 214, 110),
                                [(d, cy - 7), (d + 6, cy), (d, cy + 7), (d - 6, cy)])
        _PANEL_CACHE[(title, rect.w, rect.h)] = s
    screen.blit(s, rect)


def _fade_overlay(screen, t0):
    """场景开场淡入：0.4秒黑幕渐隐"""
    a = max(0, 255 - int((pygame.time.get_ticks() - t0) / 0.4 * 255))
    if a > 0:
        ov = pygame.Surface((VIEW_W, VIEW_H))
        ov.fill((0, 0, 0))
        ov.set_alpha(a)
        screen.blit(ov, (0, 0))


# ---------- 场景1：登录/注册 ----------
def _remember_read():
    """读取记住的账号（data/remember.txt），无则返回空串"""
    try:
        with open('data/remember.txt', encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


def _remember_write(u):
    """勾选记住→写账号；未勾选→删除记录"""
    try:
        if u:
            with open('data/remember.txt', 'w', encoding='utf-8') as f:
                f.write(u)
        else:
            os.remove('data/remember.txt')
    except OSError:
        pass


def login_scene(screen, clock):
    """像素夜景登录面板：登录/注册（注册成功直接进游戏）
    返回用户名；点X退出返回 None"""
    pygame.display.set_caption('Python RPG - 登录')
    f20, f16 = get_font(20), get_font(16)
    bg = login_bg_surface()
    parts = Particles(40, (255, 214, 120))        # 金色萤火粒子
    t0 = pygame.time.get_ticks()
    user = TextBox(250, 196, 300, 42, placeholder='请输入账号', icon='user')
    pwd = TextBox(250, 254, 300, 42, mask=True, ime_off=True,
                  placeholder='请输入密码', icon='lock')
    saved = _remember_read()
    user.text = saved
    remember = Checkbox(252, 312, '记住账号', checked=bool(saved))
    btn_login = Button((290, 348, 220, 46), '登 录', 22, style='gold')
    btn_reg = Button((290, 348, 220, 46), '注 册', 22, style='gold')
    # 底部文字链接：登录模式=注册账号/忘记密码；注册模式=返回登录
    f18 = get_font(18)
    link_reg_s = f18.render('注册账号', True, (206, 214, 232))
    link_back_s = f18.render('« 返回登录', True, (206, 214, 232))
    link_forgot_s = f18.render('忘记密码?', True, (206, 214, 232))
    link_reg_rect = pygame.Rect(246, 412, 100, 26)
    link_back_rect = pygame.Rect(246, 412, 120, 26)
    link_forgot_rect = pygame.Rect(554 - link_forgot_s.get_width(), 412,
                                   link_forgot_s.get_width() + 8, 26)
    hint = f16.render('测试账号：test / 123456', True, HINT)
    reg_mode = False
    boxes = [user, pwd]
    msg, msg_surf = '', None        # 提示信息：内容变了才重渲染

    def set_msg(text, color=(255, 176, 96)):
        nonlocal msg, msg_surf
        msg = text
        msg_surf = get_font(18).render(text, True, color) if text else None

    def switch_to(box):
        for b in boxes:
            b.set_active(b is box)

    def try_login():
        u, p = user.text.strip(), pwd.text
        if not u or not p:
            set_msg('请输入用户名和密码')
            return None
        if db.verify_account(u, p):
            _remember_write(u if remember.checked else '')
            set_ime(True)
            return u
        set_msg('账号不存在或密码错误')
        return None

    def try_register():
        u, p = user.text.strip(), pwd.text
        if not u or not p:
            set_msg('请输入用户名和密码')
            return None
        if len(p) < 4:
            set_msg('密码至少4位')
            return None
        ok, why = db.add_account(u, p)
        if ok:
            set_ime(True)
            return u
        set_msg(why, (255, 120, 120))
        return None

    switch_to(user)
    while True:
        dt = clock.tick(60) / 1000.0
        mouse = pygame.mouse.get_pos()
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                return None
            if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for b in boxes:
                    if b.rect.collidepoint(e.pos):
                        switch_to(b)
                if reg_mode:
                    if link_back_rect.collidepoint(e.pos):
                        reg_mode, msg, msg_surf = False, '', None
                else:
                    if remember.hit(e.pos):
                        remember.checked = not remember.checked
                    elif link_reg_rect.collidepoint(e.pos):
                        reg_mode, msg, msg_surf = True, '', None
                    elif link_forgot_rect.collidepoint(e.pos):
                        set_msg('暂未开放找回：可先用测试账号 test / 123456')
                if btn_login.hit(e.pos) and not reg_mode:
                    r = try_login()
                    if r:
                        return r
                elif btn_reg.hit(e.pos) and reg_mode:
                    r = try_register()
                    if r:
                        return r
            if e.type == pygame.KEYDOWN:
                if e.key == pygame.K_TAB:
                    switch_to(pwd if user.active else user)
                elif e.key == pygame.K_RETURN:
                    r = try_register() if reg_mode else try_login()
                    if r:
                        return r
                else:
                    for b in boxes:
                        if b.handle_key(e):
                            break

        screen.blit(bg, (0, 0))
        parts.draw(screen, pygame.time.get_ticks() / 1000.0, dt)
        _draw_panel(screen, '注册账号' if reg_mode else '登录账号')
        for b in boxes:
            b.draw(screen, f20, f16)
        if reg_mode:
            btn_reg.draw(screen, mouse)
            screen.blit(link_back_s, link_back_rect.topleft)
        else:
            remember.draw(screen)
            btn_login.draw(screen, mouse)
            screen.blit(link_reg_s, link_reg_rect.topleft)
            screen.blit(link_forgot_s, link_forgot_rect.topleft)
        if msg_surf:
            screen.blit(msg_surf, (VIEW_W // 2 - msg_surf.get_width() // 2, 474))
        screen.blit(hint, (VIEW_W // 2 - hint.get_width() // 2, 510))
        _fade_overlay(screen, t0)
        pygame.display.flip()


# ---------- 场景2：主菜单 ----------
def menu_scene(screen, clock, username):
    """像素风主菜单：返回 'start'、'local_coop' 或 'settings'。
    Esc 回退到登录界面返回 'back'；点X/退出游戏返回 None"""
    pygame.display.set_caption('Python RPG - 主菜单')
    bg = menu_bg_surface()
    parts = Particles(30, (255, 232, 150))
    t0 = pygame.time.get_ticks()
    title = _gold_title('Python RPG', 56)
    hello = get_font(20).render(f'欢迎你，{username}', True, (255, 224, 130))
    hint = get_font(16).render(
        'Esc 返回登录 · 游戏内：移动/攻击/背包/技能可在「设置」中改键', True, (190, 200, 222))
    buttons = (
        ('start', Button((280, 250, 240, 52), '单人游戏', 24, style='gold', icon='play')),
        ('local_coop', Button((280, 316, 240, 52), '本地双人', 24, icon='play')),
        ('online', Button((280, 378, 240, 48), '网络联机', 24, icon='play')),
        ('settings', Button((280, 434, 240, 46), '设  置', 24, icon='gear')),
        (None, Button((280, 488, 240, 46), '退出游戏', 24, icon='exit')),
    )
    while True:
        dt = clock.tick(60) / 1000.0
        mouse = pygame.mouse.get_pos()
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                return None
            if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
                return 'back'
            if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for action, button in buttons:
                    if button.hit(e.pos):
                        return action
        screen.blit(bg, (0, 0))
        parts.draw(screen, pygame.time.get_ticks() / 1000.0, dt)
        screen.blit(title, (VIEW_W // 2 - title.get_width() // 2, 92))
        screen.blit(hello, (VIEW_W // 2 - hello.get_width() // 2, 196))
        for _, button in buttons:
            button.draw(screen, mouse)
        screen.blit(hint, (VIEW_W // 2 - hint.get_width() // 2, 552))
        settings.apply_brightness(screen)      # 亮度全场景生效
        _fade_overlay(screen, t0)
        pygame.display.flip()


# ---------- 场景2.5：设置 ----------
SET_PANEL = pygame.Rect(140, 55, 520, 500)
SLIDER = pygame.Rect(320, 148, 250, 10)        # 亮度滑条轨道
KEY_Y0, KEY_DY = 200, 40                       # 键位行起始y与行距


class Slider:
    """亮度滑条：轨道+可拖动圆钮，值域0.5~1.5，拖动时实时写回settings"""

    def __init__(self, rect, get_val, set_val):
        self.rect = rect
        self.get_val, self.set_val = get_val, set_val
        self.drag = False

    def knob_x(self):
        t = (self.get_val() - BRIGHT_MIN) / (BRIGHT_MAX - BRIGHT_MIN)
        return self.rect.left + int(t * (self.rect.w - 16))

    def _apply(self, mx):
        t = min(1.0, max(0.0, (mx - self.rect.left - 8) / (self.rect.w - 16)))
        self.set_val(BRIGHT_MIN + t * (BRIGHT_MAX - BRIGHT_MIN))

    def handle(self, e):
        """处理鼠标事件；MOUSEMOTION需在按住左键时传入"""
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            if pygame.Rect(self.knob_x() - 10, self.rect.top - 10, 36, 32) \
                    .collidepoint(e.pos) or \
                    pygame.Rect(self.rect).inflate(0, 24).collidepoint(e.pos):
                self.drag = True
                self._apply(e.pos[0])
        elif e.type == pygame.MOUSEMOTION and self.drag:
            self._apply(e.pos[0])
        elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
            self.drag = False

    def draw(self, screen, font):
        r = self.rect
        pygame.draw.rect(screen, (24, 30, 52), r, border_radius=5)
        pygame.draw.rect(screen, (110, 120, 150), r, 1, border_radius=5)
        kx = self.knob_x()
        pygame.draw.rect(screen, (250, 205, 90),
                         (r.x, r.y, kx - r.x + 6, r.h), border_radius=5)  # 已选段
        pygame.draw.circle(screen, (255, 224, 130), (kx + 8, r.centery), 9)
        pygame.draw.circle(screen, (96, 60, 14), (kx + 8, r.centery), 9, 2)
        vs = font.render(f'{int(self.get_val() * 100)}%', True, (255, 224, 130))
        screen.blit(vs, (r.right + 16, r.centery - vs.get_height() // 2))


def settings_scene(screen, clock, in_game=False):
    """设置界面：亮度滑条 + 键位改键（键位表可直接查看）
    in_game=True 为游戏内暂停设置，多一个「退出游戏」回主菜单重选职业
    返回 None（返回上级）；游戏内点退出返回 'exit'；点X返回 'quit'"""
    pygame.display.set_caption('Python RPG - 游戏设置' if in_game else 'Python RPG - 设置')
    bg = menu_bg_surface()
    parts = Particles(24, (255, 232, 150))
    t0 = pygame.time.get_ticks()
    f18, f16 = get_font(18), get_font(16)
    hint = f16.render('点击键位框后按新键完成改键（Esc取消） · 技能1-4固定数字键'
                      + (' · 游戏已暂停' if in_game else ''), True, HINT)
    slider = Slider(SLIDER, lambda: settings.brightness,
                    lambda v: (setattr(settings, 'brightness', v), settings.save()))
    actions = list(KEY_LABELS)
    key_btns = {a: pygame.Rect(330, KEY_Y0 + i * KEY_DY, 200, 32)
                for i, a in enumerate(actions)}
    listening = None               # 正在等待改键的动作名
    btn_reset = Button((165, 492, 150, 42), '恢复默认', 20)
    btn_back = Button((325, 492, 150, 42), '返回游戏' if in_game else '返回主菜单', 20)
    btn_exit = Button((485, 492, 155, 42), '退出游戏', 20) if in_game else None
    _fsurf = {}

    def key_surf(action):
        """键位框上的文字（按键名/等待输入），变化才重渲染；缓存键带模式前缀防冲突"""
        if listening == action:
            ck, text, col = 'L', '请按新键...', (255, 224, 130)
        else:
            name = settings.key_name(settings.keys[action])
            ck, text, col = 'N' + name, name, TXT
        if ck not in _fsurf:
            _fsurf[ck] = f18.render(text, True, col)
        return _fsurf[ck]

    def rebind(action, key):
        settings.keys[action] = key
        for a2, k2 in settings.keys.items():       # 冲突键让位给默认值
            if a2 != action and k2 == key:
                settings.keys[a2] = DEFAULT_KEYS[a2]
        settings.save()

    while True:
        dt = clock.tick(60) / 1000.0
        mouse = pygame.mouse.get_pos()
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                return 'quit'
            if e.type == pygame.KEYDOWN and listening is None \
                    and e.key == pygame.K_ESCAPE:
                return None
            slider.handle(e)
            if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for a in actions:
                    if key_btns[a].collidepoint(e.pos):
                        listening = a
                if btn_back.hit(e.pos):
                    return None
                if btn_exit and btn_exit.hit(e.pos):
                    return 'exit'
                if btn_reset.hit(e.pos):
                    settings.reset()
            if e.type == pygame.KEYDOWN and listening is not None:
                if e.key != pygame.K_ESCAPE:
                    rebind(listening, e.key)
                listening = None
        screen.blit(bg, (0, 0))
        parts.draw(screen, pygame.time.get_ticks() / 1000.0, dt)
        _draw_panel(screen, '设  置', SET_PANEL)
        ls = f18.render('游戏亮度', True, TXT)
        screen.blit(ls, (236, SLIDER.centery - ls.get_height() // 2))
        slider.draw(screen, f18)
        for i, a in enumerate(actions):
            lab = f18.render(KEY_LABELS[a], True, TXT)
            screen.blit(lab, (300 - lab.get_width(), KEY_Y0 + i * KEY_DY + 7))
            r = key_btns[a]
            hot = (listening == a)
            pygame.draw.rect(screen, (26, 32, 52) if not hot else (40, 48, 76),
                             r, border_radius=6)
            pygame.draw.rect(screen, (255, 214, 110) if hot else (100, 112, 145),
                             r, 2 if hot else 1, border_radius=6)
            ks = key_surf(a)
            screen.blit(ks, (r.centerx - ks.get_width() // 2,
                             r.centery - ks.get_height() // 2))
        btn_reset.draw(screen, mouse)
        btn_back.draw(screen, mouse)
        if btn_exit:
            btn_exit.draw(screen, mouse)
        screen.blit(hint, (VIEW_W // 2 - hint.get_width() // 2, 562))
        settings.apply_brightness(screen)      # 亮度全场景生效
        _fade_overlay(screen, t0)
        pygame.display.flip()


def _draw_stat_icon(s, kind, x, y):
    """属性小图标：hp红心 / atk剑 / df盾（12x12像素画）"""
    if kind == 'hp':
        pygame.draw.circle(s, (228, 82, 82), (x + 4, y + 4), 3)
        pygame.draw.circle(s, (228, 82, 82), (x + 8, y + 4), 3)
        pygame.draw.polygon(s, (228, 82, 82),
                            [(x + 1, y + 6), (x + 11, y + 6), (x + 6, y + 12)])
    elif kind == 'atk':
        pygame.draw.line(s, (235, 235, 245), (x + 2, y + 10), (x + 9, y + 3), 2)
        pygame.draw.line(s, (205, 165, 60), (x + 4, y + 3), (x + 8, y + 7), 2)
    else:
        pygame.draw.polygon(s, (95, 145, 235),
                            [(x + 6, y), (x + 12, y + 2), (x + 12, y + 7),
                             (x + 6, y + 12), (x, y + 7), (x, y + 2)])


def _draw_seg_bar(screen, x, y, filled, color):
    """10格分段属性条：filled=亮格数"""
    for i in range(10):
        r = pygame.Rect(x + i * 15, y, 12, 14)
        pygame.draw.rect(screen, color if i < filled else (56, 62, 86),
                         r, border_radius=3)


# ---------- 场景3：选择职业 ----------
def create_scene(screen, clock, username, *, player_number=None):
    """像素风选择职业：4张立绘卡片 + 属性分段条
    返回 (角色名, 职业id)；Esc 回退主菜单返回 None；点X返回 'quit'"""
    title = '选择职业' if player_number is None else f'玩家 {player_number} 选择职业'
    default_name = '玩家' if player_number is None else f'玩家 {player_number}'
    pygame.display.set_caption(f'Python RPG - {title}')
    cls_db = db.load_classes()                     # 职业属性来自 SQLite
    # 立绘预缩放：等比缩进卡片图区（96x112内）
    art = {}
    for cid, _ in CLASSES:
        path = os.path.join(ASSETS, '英雄和怪物', f'cls_{cid}.png')
        img = pygame.image.load(path).convert_alpha()
        img = img.subsurface(img.get_bounding_rect(min_alpha=128))
        w, h = img.get_size()
        k = min(96 / w, 112 / h)
        art[cid] = pygame.transform.smoothscale(
            img, (int(w * k), int(h * k)))

    f20, f16 = get_font(20), get_font(16)
    f22, f18 = get_font(22, bold=True), get_font(18)
    title_surface = f22.render(title if player_number is not None else '选 择 职 业',
                              True, (255, 214, 110))
    # 满格基准：各属性在四个职业中的最大值（分段条做横向对比）
    max_v = {s: max(c[s] for c in cls_db.values())
             for s in ('base_hp', 'base_atk', 'base_df')}
    hint = f16.render('A/D 或左右键切换 · 点击卡片选择 · 回车确认', True, HINT)
    parts = Particles()
    t0 = pygame.time.get_ticks()
    name = TextBox(110, 392, 210, 36, placeholder='角色名（可留空）')
    name.set_active(True)          # 角色名保留输入法，可输中文
    btn = Button((325, 452, 150, 44), '确认选择', 22, style='gold')
    cls_idx = 0

    def switch_to(box):
        name.set_active(box is name)

    while True:
        dt = clock.tick(60) / 1000.0
        mouse = pygame.mouse.get_pos()
        now = pygame.time.get_ticks()
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                return 'quit'
            if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for i, r in enumerate(CARDS):
                    if r.collidepoint(e.pos):
                        cls_idx = i
                if name.rect.collidepoint(e.pos):
                    switch_to(name)
                if btn.hit(e.pos):
                    return name.text.strip() or default_name, CLASSES[cls_idx][0]
            if e.type == pygame.KEYDOWN:
                if e.key == pygame.K_ESCAPE:       # 回退主菜单
                    return None
                elif e.key in (pygame.K_LEFT, pygame.K_a):
                    cls_idx = (cls_idx - 1) % len(CLASSES)
                elif e.key in (pygame.K_RIGHT, pygame.K_d):
                    cls_idx = (cls_idx + 1) % len(CLASSES)
                elif e.key == pygame.K_RETURN:
                    return name.text.strip() or default_name, CLASSES[cls_idx][0]
                else:
                    name.handle_key(e)

        screen.blit(bg_surface(), (0, 0))
        parts.draw(screen, now / 1000.0, dt)

        # ---- 顶部装饰标题栏 ----
        tb = pygame.Rect(250, 22, 300, 46)
        pygame.draw.rect(screen, (36, 44, 72), tb, border_radius=8)
        pygame.draw.rect(screen, (15, 19, 34), tb, 2, border_radius=8)
        screen.blit(title_surface, title_surface.get_rect(center=tb.center))
        for side in (-1, 1):
            d = tb.centerx + side * (title_surface.get_width() // 2 + 26)
            pygame.draw.polygon(screen, (255, 214, 110),
                                [(d, tb.centery - 6), (d + 5, tb.centery),
                                 (d, tb.centery + 6), (d - 5, tb.centery)])

        # ---- 职业卡片（选中金框） ----
        for i, (cid, cname) in enumerate(CLASSES):
            r = CARDS[i]
            sel = (i == cls_idx)
            body = pygame.Surface(r.size, pygame.SRCALPHA)
            pygame.draw.rect(body, (44, 52, 80) if sel else (34, 40, 62),
                             body.get_rect(), border_radius=10)
            screen.blit(body, r)
            if sel:                                # 金色双线框
                pygame.draw.rect(screen, (250, 205, 90), r, 3, border_radius=10)
                pygame.draw.rect(screen, (255, 236, 170),
                                 r.inflate(-6, -6), 1, border_radius=7)
            else:
                pygame.draw.rect(screen, (75, 84, 110), r, 1, border_radius=10)
            im = art[cid]
            screen.blit(im, (r.centerx - im.get_width() // 2,
                             r.y + 16 + (112 - im.get_height()) // 2))
            ns = f20.render(cname, True,
                            (255, 224, 130) if sel else TXT)
            screen.blit(ns, (r.centerx - ns.get_width() // 2, r.bottom - 32))

        # ---- 底部信息面板 ----
        pygame.draw.rect(screen, (34, 40, 62), INFO_PANEL, border_radius=10)
        pygame.draw.rect(screen, (75, 84, 110), INFO_PANEL, 1, border_radius=10)
        cid, cname = CLASSES[cls_idx]
        arrow = f22.render(f'— {cname} —', True, (255, 214, 110))
        screen.blit(arrow, (118, 306))
        desc = f18.render(CLASS_DESC[cid], True, TXT)
        screen.blit(desc, (118, 348))
        name.draw(screen, f20, f16)
        # 右侧三行分段属性条（数值+10格对比条）
        cfg = cls_db[cid]
        for row, (lab, key, icon, color) in enumerate((
                ('生命', 'base_hp', 'hp', (230, 85, 85)),
                ('攻击', 'base_atk', 'atk', (245, 180, 70)),
                ('防御', 'base_df', 'df', (100, 150, 240)))):
            y = 316 + row * 34
            _draw_stat_icon(screen, icon, 430, y + 1)
            ls = f18.render(f'{lab} {cfg[key]:g}', True, TXT)
            screen.blit(ls, (452, y - 1))
            filled = max(1, round(cfg[key] / max_v[key] * 10))
            _draw_seg_bar(screen, 540, y, filled, color)

        btn.draw(screen, mouse)
        screen.blit(hint, (VIEW_W // 2 - hint.get_width() // 2, 548))
        settings.apply_brightness(screen)      # 亮度全场景生效
        _fade_overlay(screen, t0)
        pygame.display.flip()
