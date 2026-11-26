# -*- coding: utf-8 -*-
"""游戏内面板：背包面板（B）和技能面板（K），键盘操作
面板类只管"显示+把按键翻译成对 world 的调用"，不含游戏规则。
"""
import pygame
from core.growth import SKILLS, ITEMS, MAX_SKILL_LEVEL, LEARN_COST
from core.combat import next_exp

PANEL_BG = (20, 22, 30, 225)      # 半透明面板底色（RGBA）
SEL = (110, 160, 255)
GOLD = (255, 210, 90)
SLOT_NAMES = {'weapon': '武器', 'armor': '护甲', 'boots': '鞋子'}


def _panel_surface(w, h):
    """新建半透明面板图层"""
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill(PANEL_BG)
    return s


class BagPanel:
    """背包面板：↑↓选择 U使用 E穿戴 Q卸下当前选中装备槽"""

    def __init__(self):
        self.open = False
        self.sel = 0

    def toggle(self):
        self.open = not self.open
        self.sel = 0

    def handle_key(self, e, world, pid):
        """处理面板打开时的按键（返回 None 即可，动作直接生效）"""
        p = world.players.get(pid)
        if not p or not self.inventory_len(p):
            if e.key in (pygame.K_UP, pygame.K_DOWN, pygame.K_u, pygame.K_e):
                return
        n = self.inventory_len(p) if p else 0
        if e.key == pygame.K_UP:
            self.sel = (self.sel - 1) % max(n, 1)
        elif e.key == pygame.K_DOWN:
            self.sel = (self.sel + 1) % max(n, 1)
        elif not n:
            return
        elif e.key == pygame.K_u:                       # 使用（药水）
            item_id = p.inventory[self.sel]['id']
            world.use_item(pid, item_id)
        elif e.key == pygame.K_e:                       # 穿戴（装备类）
            item_id = p.inventory[self.sel]['id']
            if ITEMS[item_id]['type'] == 'equip':
                world.equip_item(pid, item_id)
                self.sel = min(self.sel, max(len(p.inventory) - 1, 0))

    @staticmethod
    def inventory_len(p):
        return len(p.inventory)

    def draw(self, screen, world, pid, font):
        p = world.players.get(pid)
        if not p:
            return
        panel = _panel_surface(360, 460)
        screen.blit(panel, (210, 70))
        x, y = 230, 84
        screen.blit(font.render('背 包', True, GOLD), (x, y))
        y += 34
        screen.blit(font.render('↑↓选择 U使用 E穿戴 Q卸下', True, (160, 160, 170)), (x, y))
        y += 30
        if not p.inventory:
            screen.blit(font.render('（空，打怪掉落装备和药水）', True, (160, 160, 170)), (x, y))
        for i, slot in enumerate(p.inventory):
            cfg = ITEMS[slot['id']]
            color = SEL if i == self.sel else (220, 220, 220)
            prefix = '▶ ' if i == self.sel else '  '
            screen.blit(font.render(f'{prefix}{cfg["name"]} x{slot["count"]}  {cfg["desc"]}',
                                     True, color), (x, y))
            y += 26
        # 装备栏
        y += 10
        screen.blit(font.render('已装备：', True, GOLD), (x, y))
        y += 26
        for slot_key in ('weapon', 'armor', 'boots'):
            item_id = p.equipment.get(slot_key)
            name = ITEMS[item_id]['name'] if item_id else '无'
            screen.blit(font.render(f'  {SLOT_NAMES[slot_key]}：{name}', True, (200, 200, 210)), (x, y))
            y += 24

    def handle_unequip_keys(self, e, world, pid):
        """面板打开时 Q+1/2/3 卸下武器/护甲/鞋子（由 main 转发）"""
        slots = ('weapon', 'armor', 'boots')
        if e.key == pygame.K_q:
            world.unequip_item(pid, slots[self.sel % 3])


class SkillPanel:
    """技能面板：↑↓选择 L学习/升级（花技能点）"""

    ORDER = ['slash', 'whirl', 'fireball', 'heal']     # 展示顺序

    def __init__(self):
        self.open = False
        self.sel = 0

    def toggle(self):
        self.open = not self.open
        self.sel = 0

    def handle_key(self, e, world, pid):
        if e.key == pygame.K_UP:
            self.sel = (self.sel - 1) % len(self.ORDER)
        elif e.key == pygame.K_DOWN:
            self.sel = (self.sel + 1) % len(self.ORDER)
        elif e.key == pygame.K_l:
            world.learn_skill(pid, self.ORDER[self.sel])

    def draw(self, screen, world, pid, font):
        p = world.players.get(pid)
        if not p:
            return
        panel = _panel_surface(420, 300)
        screen.blit(panel, (190, 140))
        x, y = 210, 156
        screen.blit(font.render(f'技 能（剩余技能点：{p.skill_points}）', True, GOLD), (x, y))
        y += 34
        screen.blit(font.render('↑↓选择 L学习/升级  Esc关闭', True, (160, 160, 170)), (x, y))
        y += 32
        for sid in self.ORDER:
            cfg = SKILLS[sid]
            lv = p.skills.get(sid, 0)
            sel = (sid == self.ORDER[self.sel])
            color = SEL if sel else (220, 220, 220)
            state = f'Lv{lv}/{MAX_SKILL_LEVEL}' if lv else '未学习'
            extra = ''
            if lv and lv < MAX_SKILL_LEVEL:
                extra = f'（升级花{LEARN_COST}点）'
            elif lv == 0:
                extra = f'（学习花{LEARN_COST}点）'
            screen.blit(font.render(
                f'{"▶" if sel else " "} [{cfg["key"]}] {cfg["name"]}  {state}{extra}', True, color), (x, y))
            y += 24
            screen.blit(font.render(f'    {cfg["desc"]}', True, (170, 170, 180)), (x, y))
            y += 26


def draw_skill_bar(screen, p, font):
    """底部技能栏：4格，显示按键/名称/等级/冷却进度条"""
    n = 4
    size = 58
    gap = 8
    total = n * size + (n - 1) * gap
    x0 = (800 - total) // 2
    y = 600 - size - 10
    for i, sid in enumerate(SkillPanel.ORDER):
        cfg = SKILLS[sid]
        lv = p.skills.get(sid, 0)
        cd = p.skill_cd.get(sid, 0)
        rect = pygame.Rect(x0 + i * (size + gap), y, size, size)
        bg = (45, 50, 65) if lv else (35, 35, 42)
        pygame.draw.rect(screen, bg, rect, border_radius=8)
        pygame.draw.rect(screen, (100, 110, 140), rect, 1, border_radius=8)
        if lv:
            color = (235, 235, 235)
            screen.blit(font.render(f'{cfg["key"]}', True, GOLD), (rect.x + 4, rect.y + 2))
            screen.blit(font.render(cfg["name"][:2], True, color), (rect.x + 18, rect.y + 8))
            screen.blit(font.render(f'L{lv}', True, color), (rect.x + 18, rect.y + 30))
            # 冷却进度条
            if cd > 0:
                w = int((size - 8) * cd / cfg['cd'])
                pygame.draw.rect(screen, (200, 80, 80),
                                 pygame.Rect(rect.x + 4, rect.y + size - 8, w, 4))
        else:
            screen.blit(font.render('未学', True, (90, 90, 100)), (rect.x + 12, rect.y + 20))
