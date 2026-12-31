"""1280×720 联机大厅：场景图来自提供的模板，控件、角色独立绘制。"""
import math
import os

import pygame as pg

from client.animator import ASSETS, SpriteSheet
from client.fonts import get_font
from client.scenes import CLASSES

SIZE = (1280, 720)
GOLD = (255, 219, 132)
PALE = (249, 244, 255)
MUTED = (186, 178, 207)
MINT = (124, 242, 165)
DARK = (29, 25, 44)


def panel(s, rect, fill=DARK, border=(108, 91, 128), radius=9):
    r = pg.Rect(rect)
    pg.draw.rect(s, (20, 14, 31), r.inflate(6, 6), border_radius=radius)
    pg.draw.rect(s, border, r, border_radius=radius)
    pg.draw.rect(s, fill, r.inflate(-4, -4), border_radius=radius-2)


def text(s, value, x, y, size=18, color=PALE, width=500, bold=False):
    font = get_font(size, bold)
    if font.size(value)[0] > width:
        while value and font.size(value + '…')[0] > width:
            value = value[:-1]
        value += '…'
    label = font.render(value, True, color)
    s.blit(label, label.get_rect(center=(x, y)))


def crown(s, x, y):
    points = [(x+i, y+j) for i, j in [(-17,-9),(-7,-2),(0,-14),(7,-2),(17,-9),(13,10),(-13,10)]]
    pg.draw.polygon(s, (255, 184, 40), points)
    pg.draw.polygon(s, (60, 29, 36), points, 3)
    pg.draw.line(s, (255, 241, 142), (x-10,y+4), (x+10,y+4), 3)
    pg.draw.rect(s, (202, 58, 60), (x-2,y-4,5,6))


class LobbyView:
    def __init__(self):
        self.bg = pg.image.load(os.path.join(ASSETS, 'lobby.png')).convert()
        self.frames = {}
        for cls, _ in CLASSES:
            knight = cls == 'knight'
            sheet = SpriteSheet('hero_knight_motion.png' if knight else f'motion/{cls}.png',
                                4, 9 if knight else 19)
            for row in (0, 2, 3):
                for col in range(6 if knight else 7):
                    image = sheet.frame(row, col)
                    cropped = image.subsurface(image.get_bounding_rect(min_alpha=80))
                    self.frames[cls, row, col] = pg.transform.scale_by(cropped, 3)
        self.hits = []
        self.arrivals = {}
        self.shade = pg.Surface(SIZE, pg.SRCALPHA)
        self.shade.fill((9, 6, 25, 174))

    def button(self, s, action, rect, label, gold=False, size=19, enabled=True):
        r = pg.Rect(rect)
        hot = enabled and r.collidepoint(self.mouse)
        if enabled:
            self.hits.append((r, action))
        if hot:
            r = r.move(0, 2 if pg.mouse.get_pressed()[0] else -2)
        if gold and enabled:
            panel(s, r.inflate(6, 6), (192, 104, 31), (255, 212, 94))
            pg.draw.rect(s, (255, 206 if hot else 186, 64), r.inflate(-4,-4), border_radius=6)
            pg.draw.line(s, (255, 246, 161), (r.left+6,r.top+4), (r.right-6,r.top+4), 3)
            color = (70, 35, 21)
        else:
            panel(s, r, (68, 54, 85) if hot else (43, 37, 60), GOLD if hot else (99, 83, 113))
            color = (GOLD if hot else PALE) if enabled else (151, 142, 172)
        text(s, label, *r.center, size, color, r.width-10, gold)

    def roster(self, s, ui, t):
        room = ui.room
        members = room['players'] if room else []
        self.arrivals = {p['id']: self.arrivals.get(p['id'], t) for p in members}
        slots = {p['slot']: p for p in members}
        count = 5 if room else 4
        for i in range(count):
            x = 310 + 141*i if room else 344 + 167*i
            p = slots.get(i)
            me = p['id'] == ui.pid if p else not room and i == ui.choice
            for y, w, h, color in [(469,132,40,'#241e36'),(460,128,38,'#534a68'),
                                    (448,128,42,'#786988'),(443,130,32,'#423955'),
                                    (437,128,32,'#eac37e' if me else '#aea2b1'),(439,116,24,'#74637a')]:
                pg.draw.ellipse(s, color, (x-w//2,y,w,h))
            if not room:
                self.hits.append((pg.Rect(x-76,302,152,200), ('choice', i)))
                name = CLASSES[i][1]
                cls = CLASSES[i][0]
            elif p:
                name, cls = p['name'], p['cls']
            else:
                text(s, '+', x, 406, 46, PALE, bold=True)
                text(s, '等待加入', x, 482, 16, MUTED)
                continue
            panel(s, (x-59,463,118,34), border=GOLD if me else (107, 90, 125))
            text(s, name, x, 480, 18, GOLD if me else PALE, 106)
            if p:
                owner = p['id'] == room['owner']
                status = '房主 · 已准备' if owner else '已准备' if p['ready'] else '未准备'
                panel(s, (x-58,501,116,28), fill=(36,30,47))
                text(s, status, x, 515, 15, MINT if p['ready'] else GOLD)
                if ui.pid == room['owner'] and not owner:
                    self.button(s, ('kick', p['id']), (x-34,282,68,30), '移出', size=16)
            elif me:
                text(s, '已选择', x, 514, 16, GOLD)
        # 单独绘制行走层，避免相邻底座遮住经过的角色。
        for i in range(count):
            p = slots.get(i)
            if room and not p:
                continue
            cls = p['cls'] if room else CLASSES[i][0]
            x = 310 + 141*i if room else 344 + 167*i
            start = -60 if i < 3 else 1340
            progress = min(1, (t-self.arrivals[p['id']])/1.25) if room else 1
            row, col = 0, 0
            if progress < 1:
                row = 3 if start < x else 2
                col = 1 + int(progress*15) % (5 if cls == 'knight' else 6)
                x = round(start + (x-start)*progress)
            sprite = self.frames[cls,row,col]
            y = 450 + round(2*math.sin(3*t+i))
            s.blit(sprite, sprite.get_rect(midbottom=(x,y)))
            if p and p['id'] == room['owner']:
                crown(s, x, y-sprite.get_height()-21+round(3*math.sin(4*t)))

    def draw(self, s, ui, t, mouse):
        self.mouse = mouse
        self.hits.clear()
        s.blit(self.bg, (0,0))
        panel(s, (12,163,218,253))
        nav = [('home','联机大厅'), ('create','创建房间'), ('join','加入房间'),
               ('server','服务器设置'), ('exit','离开房间' if ui.room else '返回主菜单')]
        for i, (action, title) in enumerate(nav):
            self.button(s, action, (23,173+i*49,196,40), title, not i, 19, not ui.room or i in (0,4))
            x, y = 45, 193+i*49
            ink = (81,44,28) if not i else MUTED
            if not i:
                pg.draw.circle(s,ink,(x,y),10,2)
                pg.draw.ellipse(s,ink,(x-5,y-10,10,20),2)
                pg.draw.line(s,ink,(x-10,y),(x+9,y),2)
            elif i==1:
                pg.draw.rect(s,ink,(x-2,y-9,5,19))
                pg.draw.rect(s,ink,(x-9,y-2,19,5))
            elif i==3:
                for j in range(3):
                    pg.draw.rect(s,ink,(x-9,y-8+j*6,18,4))
            else:
                sign = 1 if i==2 else -1
                pg.draw.line(s,ink,(x-9,y),(x+9,y),3)
                pg.draw.lines(s,ink,False,[(x,y-8),(x+sign*9,y),(x,y+8)],3)
        for x in (404, 503, 614, 721, 841):
            glow = pg.Surface((80,80), pg.SRCALPHA)
            for r in range(38,0,-3):
                pg.draw.circle(glow,(255,195,61,int((40-r)*(1+0.4*math.sin(3*t)))),(40,40),r)
            s.blit(glow,(x-40,0))
        self.roster(s, ui, t)
        panel(s,(958,16,305,54))
        pg.draw.circle(s, MINT if ui.connected else (252,118,98), (982,43), 7)
        status = f'在房玩家 {ui.online} 人   ·   {ui.latency} ms' if ui.connected else ui.status
        text(s, status, 1122,43,18, PALE,244)
        panel(s,(958,86,305,457))
        text(s,'房间列表',1040,119,23,GOLD,bold=True)
        self.button(s,'refresh',(1168,102,78,34),'刷新',size=16)
        if not ui.rooms:
            text(s,'暂无房间' if ui.connected else '尚未连接服务器',1110,285,20)
            text(s,'创建房间，邀请队友加入' if ui.connected else '点击下方按钮配置地址',1110,322,16,MUTED)
            if not ui.connected:
                self.button(s,'server',(1020,366,180,41),'连接服务器',True,17)
        for i, r in enumerate(ui.rooms):
            y = 149 + i*68
            active = not ui.room and not r['started'] and r['count'] < 5
            box = pg.Rect(970,y,280,60)
            panel(s,box,(46,39,65),GOLD if active and box.collidepoint(mouse) else (73,61,88))
            if active:
                self.hits.append((box,('enter',r['room'])))
            text(s,r['owner']+' 的队伍',1069,y+17,17,PALE,182)
            text(s,'地下城  ·  '+r['room'],1069,y+43,15,MUTED)
            text(s,f"{r['count']}/5",1208,y+17,17,GOLD)
            tag = '游戏中' if r['started'] else '已满' if r['count']==5 else '等待中'
            text(s,tag,1208,y+43,14,MUTED if r['started'] else MINT)
        self.button(s,'prev',(1030,499,38,32),'<',enabled=ui.page>0)
        text(s,f'{ui.page+1} / {ui.pages}',1110,515,16)
        self.button(s,'next',(1152,499,38,32),'>',enabled=ui.page+1<ui.pages)
        panel(s,(958,557,305,63))
        text(s,'第一章  ·  地下城',1110,577,18,GOLD)
        text(s,'队伍上限 5 人',1110,602,15,MUTED)
        if ui.room:
            panel(s,(421,182,347,45))
            text(s,'房间号  '+ui.room['room']+f"     {len(ui.room['players'])} / 5",595,204,21,GOLD)
            self.button(s,'copy',(359,562,161,65),'复制邀请码')
            owner = ui.pid == ui.room['owner']
            ready = all(p['ready'] for p in ui.room['players'])
            title = ('开始游戏' if ready else '等待队友准备') if owner else ('取消准备' if ui.ready else '准备')
            self.button(s,'go',(534,557,282,76),title,True,27,not owner or ready)
        else:
            self.button(s,'join',(359,562,161,65),'加入房间')
            self.button(s,'create',(534,557,282,76),'创建房间',True,29)
        for i in range(12):
            x = 330 + i*46
            y = 650 - int((t*27+i*43)%114)
            if not 350 < x < 827 or y < 546 or y > 641:
                pg.draw.rect(s,GOLD,(x,y,4,4))
        panel(s,(351,655,480,38))
        text(s,ui.notice or ('点击角色选择职业，再创建或加入房间' if not ui.room else '房主可移出队员，全员准备后开始' if ui.pid==ui.room['owner'] else '准备后等待房主开始游戏'),591,674,17,GOLD,461)
        if ui.dialog:
            self.dialog(s, ui)

    def dialog(self, s, ui):
        s.blit(self.shade,(0,0))
        self.hits.clear()
        panel(s,(384,165,512,390),border=GOLD)
        title = {'server':'服务器设置','create':'创建房间','join':'加入房间','kick':'移出队员'}[ui.dialog]
        text(s,title,640,207,27,GOLD,bold=True)
        if ui.dialog == 'kick':
            text(s,'确定移出 '+ui.target_name+' 吗？',640,328,21,width=455)
        else:
            labels = {'server':['地址与端口  ·  例如 127.0.0.1:9999'], 'create':['角色名'],
                      'join':['角色名','房间号 / 邀请码（Ctrl+V 粘贴）']}[ui.dialog]
            for i, label in enumerate(labels):
                y = 263 + i*89
                text(s,label,640,y,17,MUTED)
                box = pg.Rect(430,y+18,420,42)
                self.hits.append((box,('field',i)))
                panel(s,box,(19,18,34),GOLD if i==ui.focus else (72,66,91))
                value = ui.fields[i]
                while get_font(19).size(value)[0]>389:
                    value = value[1:]
                text(s,value + ('|' if ui.focus==i else ''),640,y+38,19)
            if ui.dialog == 'create':
                text(s,'第一章  ·  地下城     /     5 人队伍',640,384,20,GOLD)
            if ui.dialog == 'server':
                self.button(s,'remember',(502,356,276,42),('已勾选' if ui.remember else '未勾选')+'  ·  记住地址',size=17)
        text(s,ui.notice,640,442,16,GOLD,456)
        self.button(s,'cancel',(455,476,160,46),'取消')
        self.button(s,'confirm',(665,476,160,46),'连接' if ui.dialog=='server' else '确认',True)
