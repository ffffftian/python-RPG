"""网络大厅与地图共用一条 TCP 连接。"""
import time

import pygame as pg

from client.input import DirectionInput
from client.lobby_view import LobbyView, SIZE, panel, text
from client.network import Connection
from client.renderer import Renderer, VIEW_H, VIEW_W
from client.scenes import CLASSES, set_ime
from client.settings import settings
from core.protocol import parse_invite, valid_code
from core.world import STEP, World

ERRORS = {'room_full':'房间已满', 'room_not_found':'房间不存在', 'invalid_name':'请输入 1～16 个有效字符',
          'in_game':'该房间已开始游戏', 'owner_only':'仅房主可以操作', 'not_ready':'还有队友未准备',
          'invalid_target':'该玩家已离开', 'already_joined':'请先退出当前房间'}


def clipboard(value=None):
    if not pg.scrap.get_init():
        pg.scrap.init()
    if value is None:
        data = pg.scrap.get(pg.SCRAP_TEXT) or b''
        return data.replace(b'\0', b'').decode('ascii').strip()
    pg.scrap.put(pg.SCRAP_TEXT, value.encode('ascii') + b'\0')


class Online:
    def __init__(self, username):
        self.name = username[:16]
        self.choice = self.page = self.online = 0
        self.pages = 1
        self.rooms = []
        self.room = self.pid = self.dialog = self.link = None
        self.world = self.renderer = None
        self.pending = None
        self.notice = ''
        self.remember = bool(settings.endpoint)
        self.endpoint = settings.endpoint or '127.0.0.1:9999'
        self.view = LobbyView()
        try:
            self.connect(self.endpoint)
        except ValueError:
            self.connect('127.0.0.1:9999')

    def connect(self, endpoint, pending=None):
        host, port, _ = parse_invite(endpoint + '#123456')
        if self.link:
            self.link.close()
        self.endpoint = f'{host}:{port}'
        self.link = Connection(host, port)
        self.status = '正在连接…'
        self.connected = False
        self.latency = '—'
        self.pending = pending
        self.rooms = []
        self.page, self.pages = 0, 1
        self.online = 0
        self.refresh_at = 0
        self.ping_at = None

    def refresh(self):
        if self.connected:
            if self.ping_at is None:
                self.ping_at = time.monotonic()
                self.link.send('ping')
            self.link.send('list', page=self.page)
            self.refresh_at = time.monotonic() + 3

    def reset_room(self):
        self.room = self.pid = self.dialog = self.world = self.renderer = None
        self.view.arrivals.clear()
        self.view.hits.clear()
        set_ime(True)
        self.refresh_at = 0

    def handle(self, msg):
        kind = msg['type']
        if kind == 'connected':
            self.connected = True
            self.notice = ''
            if self.pending:
                self.link.send(**self.pending)
                self.pending = None
        elif kind == 'pong' and self.ping_at is not None:
            self.latency = round((time.monotonic()-self.ping_at)*1000)
            self.ping_at = None
        elif kind == 'list':
            if len(msg['rooms']) > 5 or any(not valid_code(r['room']) or type(r['count']) is not int
                    or not isinstance(r['owner'], str) or not r['owner'].isprintable()
                    or len(r['owner']) > 16 or type(r['started']) is not bool for r in msg['rooms']):
                raise ValueError('invalid_list')
            self.rooms, self.online = msg['rooms'], msg['online']
            self.page, self.pages = msg['page'], msg['pages']
        elif kind == 'error':
            self.notice = ERRORS.get(msg['code'], '操作失败：'+msg['code'])
        elif kind == 'joined':
            self.pid = msg['id']
            self.notice = ''
            self.dialog = None
        elif kind == 'room':
            team = msg['players']
            if not 1 <= len(team) <= 5 or any(p['cls'] not in dict(CLASSES) or
                    type(p['slot']) is not int or not 0 <= p['slot'] < 5 or
                    not isinstance(p['name'], str) or not 1 <= len(p['name']) <= 16
                    or not p['name'].isprintable() or type(p['ready']) is not bool for p in team):
                raise ValueError('invalid_room')
            self.room = msg
            if self.dialog == 'kick' and not any(p['id']==self.target for p in msg['players']):
                self.dialog = None
            self.ready = next(p['ready'] for p in msg['players'] if p['id']==self.pid)
            self.refresh_at = 0
            if msg['started'] and not self.world:
                self.dialog = None
                self.world = World(monsters_cfg={})
                self.previous_tick = None
                self.anim_dt = 0
                self.moves = DirectionInput(settings.keys)
                self.focused = True
                self.last_dir = (0,0)
                self.send_at = 0
                set_ime(False)
        elif kind == 'state' and self.world and msg['room']==self.room['room']:
            if type(msg['tick']) is not int or len(msg['players']) > 5:
                raise ValueError('invalid_state')
            if self.previous_tick is not None:
                self.anim_dt += (msg['tick'] - self.previous_tick) * STEP
            self.previous_tick = msg['tick']
            players = self.world.players
            for pid in set(players) - {p['id'] for p in msg['players']}:
                self.world.remove_player(pid)
            for p in msg['players']:
                pid = p['id']
                if (type(pid) is not int or p['cls'] not in dict(CLASSES)
                        or not isinstance(p['name'], str) or not p['name'].isprintable() or len(p['name'])>16
                        or not 0 <= p['x'] <= self.world.gmap.pixel_w or not 0 <= p['y'] <= self.world.gmap.pixel_h
                        or len(p['facing']) != 2 or not all(-1 <= n <= 1 for n in p['facing'])):
                    raise ValueError('invalid_player')
                if pid not in players:
                    # 服务端 ID 可能因踢人而不连续。
                    self.world.next_id = pid
                    self.world.add_player(p['name'], p['cls'])
                players[pid].x, players[pid].y = p['x'], p['y']
                players[pid].facing = tuple(p['facing'])
        elif kind in ('left','kicked'):
            self.reset_room()
            self.notice = '你已被房主移出房间' if kind=='kicked' else '已离开房间'

    def update(self):
        for msg in self.link.poll():
            try:
                self.handle(msg)
            except (KeyError, ValueError, TypeError, StopIteration, OverflowError):
                self.link.close()
                self.reset_room()
                break
        if self.link.closed.is_set():
            if self.status != '未连接':
                self.connected = False
                self.status = '未连接'
                self.rooms = []
                if self.room:
                    self.reset_room()
                self.notice = '连接已断开或服务器未启动，请检查服务器设置'
            return
        now = time.monotonic()
        if now >= self.refresh_at:
            self.refresh()
        if self.world:
            direction = self.moves.direction()
            if direction != self.last_dir or (any(direction) and now >= self.send_at):
                self.link.send('input',dx=direction[0],dy=direction[1])
                self.last_dir = direction
                self.send_at = now + .1

    def open(self, kind):
        self.dialog = kind
        self.fields = [self.endpoint] if kind=='server' else [self.name, '']
        self.focus = int(kind=='join')
        self.select_all = True
        self.notice = ''

    def confirm(self):
        if self.dialog == 'kick':
            self.link.send('kick',id=self.target)
        elif self.dialog == 'server':
            self.connect(self.fields[0].strip())
            settings.endpoint = self.endpoint if self.remember else None
            settings.save()
        else:
            name = self.fields[0].strip()
            if not 1 <= len(name) <= 16 or not name.isprintable():
                self.notice = ERRORS['invalid_name']
                return
            self.name = name
            request = dict(kind=self.dialog, name=name, cls=CLASSES[self.choice][0])
            endpoint = self.endpoint
            if self.dialog=='join':
                code = self.fields[1].strip()
                if not valid_code(code):
                    host, port, code = parse_invite(code)
                    endpoint = f'{host}:{port}'
                request['room'] = code
            if self.connected and endpoint == self.endpoint:
                self.link.send(**request)
            else:
                self.connect(endpoint, request)
        self.dialog = None
        self.notice = ''

    def action(self, action):
        if isinstance(action,tuple):
            kind, arg = action
            if kind=='choice':
                self.choice = arg
            elif kind=='field':
                self.focus = arg
                self.select_all = False
            elif kind=='enter':
                self.open('join')
                self.fields[1] = arg
            elif kind=='kick':
                self.target = arg
                self.target_name = next(p['name'] for p in self.room['players'] if p['id']==arg)
                self.open('kick')
        elif action in ('create','join','server'):
            self.open(action)
        elif action=='cancel':
            self.dialog = None
            self.notice = ''
        elif action=='confirm':
            try:
                self.confirm()
            except ValueError:
                self.notice = '请输入地址:端口' if self.dialog=='server' else '请输入六位房间号或有效邀请码'
        elif action in ('home','refresh','next','prev'):
            self.page += {'next':1,'prev':-1}.get(action,0)
            self.page = max(0,min(self.page,self.pages-1))
            self.refresh()
        elif action=='remember':
            self.remember = not self.remember
        elif action=='exit':
            if not self.room:
                return 'back'
            self.link.send('leave')
        elif action=='go':
            if self.pid==self.room['owner']:
                self.link.send('start')
            else:
                self.link.send('ready',value=not self.ready)
        elif action=='copy':
            try:
                clipboard(self.endpoint+'#'+self.room['room'])
                self.notice = '已复制本机邀请码，仅限本机' if self.endpoint.startswith('127.') else '已复制邀请码'
            except (pg.error,UnicodeError):
                self.notice = self.endpoint+'#'+self.room['room']

    def event(self, e):
        if e.type==pg.QUIT:
            return 'quit'
        if e.type==pg.KEYDOWN and e.key==pg.K_ESCAPE:
            return self.action('cancel' if self.dialog else 'exit')
        if self.world:
            if e.type==pg.WINDOWFOCUSLOST:
                self.focused = False
                self.moves.clear()
                self.link.send('input',dx=0,dy=0)
            elif e.type==pg.WINDOWFOCUSGAINED:
                self.focused = True
            elif e.type==pg.KEYDOWN and self.focused:
                self.moves.key_down(e.key)
            elif e.type==pg.KEYUP:
                self.moves.key_up(e.key)
        elif e.type==pg.MOUSEBUTTONDOWN and e.button==1:
            for box, action in self.view.hits:
                if box.collidepoint(e.pos):
                    self.view.hits.clear()
                    return self.action(action)
        elif self.dialog:
            if e.type==pg.KEYDOWN and e.key==pg.K_RETURN:
                return self.action('confirm')
            if self.dialog=='kick':
                return
            value = self.fields[self.focus]
            if e.type==pg.KEYDOWN and e.key==pg.K_TAB and self.dialog=='join':
                self.focus = 1-self.focus
                self.select_all = True
                return
            if e.type==pg.KEYDOWN and e.key==pg.K_a and e.mod & pg.KMOD_CTRL:
                self.select_all = True
                return
            if e.type==pg.KEYDOWN and e.key==pg.K_BACKSPACE:
                value = '' if self.select_all else value[:-1]
            elif e.type==pg.KEYDOWN and e.key==pg.K_v and e.mod & pg.KMOD_CTRL:
                try:
                    value = clipboard()
                except (pg.error,UnicodeError):
                    self.notice = '无法读取邀请码，请手动输入'
                    return
            elif e.type==pg.TEXTINPUT:
                value = ('' if self.select_all else value) + e.text
            else:
                return
            self.select_all = False
            self.fields[self.focus] = value[:270 if self.focus or self.dialog=='server' else 16]


def run_online(clock, username):
    screen = pg.display.set_mode(SIZE)
    pg.display.set_caption('勇者之旅 · 联机大厅')
    ui = Online(username)
    try:
        while True:
            clock.tick(60)
            for e in pg.event.get():
                result = ui.event(e)
                if result:
                    return result
            ui.update()
            if ui.world:
                if not ui.renderer:
                    screen = pg.display.set_mode((VIEW_W,VIEW_H))
                    ui.renderer = Renderer(screen, ui.world.gmap)
                ui.renderer.draw(ui.world, ui.pid, ui.anim_dt, flip=False)
                ui.anim_dt = 0
                panel(screen,(495,12,290,38))
                text(screen,f"房间 {ui.room['room']}    {len(ui.room['players'])}/5    Esc 离开",640,31,16)
            else:
                if screen.get_size()!=SIZE:
                    screen = pg.display.set_mode(SIZE)
                ui.view.draw(screen,ui,time.monotonic(),pg.mouse.get_pos())
            settings.apply_brightness(screen)
            pg.display.flip()
    finally:
        ui.link.close()
        set_ime(True)
