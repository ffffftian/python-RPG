"""由单个事件循环调用。房间变更期间不等待网络 I/O。"""
from secrets import randbelow

from core.growth import CLASSES
from core.protocol import valid_code, valid_input
from core.world import STEP, World

CAPACITY = 5
INPUT_TICKS = round(0.5 / STEP)


class RoomError(ValueError):
    pass


class Rooms:
    def __init__(self):
        self.ready = set()  # 已准备的连接；房主始终视为已准备
        self.started = set()
        self.slots = {}  # (房间号, 玩家 ID) -> 固定站位
        self.tick = 0
        self.inputs = {}  # 连接 -> (方向 x, 方向 y, 到期步数)
        self.worlds = {}
        self.members = {}  # 连接 -> (房间号, 房间内玩家 ID)

    def enter(self, connection, message):
        if connection in self.members:
            raise RoomError('already_joined')
        name, cls = message.get('name'), message.get('cls')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 16 or not name.isprintable():
            raise RoomError('invalid_name')
        if not isinstance(cls, str) or cls not in CLASSES:
            raise RoomError('invalid_class')
        if message['type'] == 'create':
            if len(self.worlds) >= 900000:
                raise RoomError('no_codes')
            code = str(100000 + randbelow(900000))
            while code in self.worlds:
                code = str(100000 + randbelow(900000))
            world = World(monsters_cfg={})
        else:
            code = message.get('room')
            if not valid_code(code) or code not in self.worlds:
                raise RoomError('room_not_found')
            world = self.worlds[code]
            if code in self.started:
                raise RoomError('in_game')
            if len(world.players) >= CAPACITY:
                raise RoomError('room_full')
        spawn = world.available_spawn()
        if spawn is None:
            raise RoomError('spawn_blocked')
        pid = world.add_player(name.strip(), cls, spawn=spawn)
        self.worlds[code] = world
        taken = {self.slots[code, other] for other in world.players if other != pid}
        self.slots[code, pid] = next(i for i in range(CAPACITY) if i not in taken)
        self.members[connection] = (code, pid)
        return code, pid

    def leave(self, connection):
        self.ready.discard(connection)
        self.inputs.pop(connection, None)
        membership = self.members.pop(connection, None)
        if membership is None:
            return None
        code, pid = membership
        world = self.worlds[code]
        del self.slots[code, pid]
        world.remove_player(pid)
        if not world.players:
            del self.worlds[code]
            self.started.discard(code)
        return code

    def directory(self, page):
        if type(page) is not int or page < 0:
            raise RoomError('invalid_page')
        codes = list(self.worlds)
        pages = max(1, (len(codes) + 4) // 5)
        page = min(page, pages - 1)
        rooms = []
        for code in codes[page * 5:page * 5 + 5]:
            players = self.worlds[code].players
            rooms.append({'room': code, 'owner': next(iter(players.values())).name,
                          'count': len(players), 'started': code in self.started})
        return {'type': 'list', 'rooms': rooms, 'page': page, 'pages': pages,
                'online': len(self.members)}

    def manage(self, connection, message):
        if connection not in self.members:
            raise RoomError('not_joined')
        code, pid = self.members[connection]
        if code in self.started:
            raise RoomError('in_game')
        owner = next(iter(self.worlds[code].players))
        kind = message['type']
        if kind == 'ready':
            if pid == owner or type(message.get('value')) is not bool:
                raise RoomError('invalid_ready')
            if message['value']:
                self.ready.add(connection)
            else:
                self.ready.discard(connection)
        elif pid != owner:
            raise RoomError('owner_only')
        elif kind == 'kick':
            target = message.get('id')
            if type(target) is not int or target == owner or target not in self.worlds[code].players:
                raise RoomError('invalid_target')
            peer = next(c for c, key in self.members.items() if key == (code, target))
            self.leave(peer)
            return code, peer
        elif kind == 'start':
            if not all(p['ready'] for p in self.snapshot(code)['players']):
                raise RoomError('not_ready')
            self.started.add(code)
        return code, None

    def set_input(self, connection, message):
        if connection not in self.members:
            raise RoomError('not_joined')
        if self.members[connection][0] not in self.started:
            raise RoomError('not_started')
        if not valid_input(message):
            raise RoomError('invalid_input')
        dx, dy = message['dx'], message['dy']
        if dx or dy:
            self.inputs[connection] = (dx, dy, self.tick + INPUT_TICKS)
        else:
            self.inputs.pop(connection, None)

    def step(self):
        self.tick += 1
        for connection, (dx, dy, expires) in list(self.inputs.items()):
            code, pid = self.members[connection]
            self.worlds[code].try_move(pid, dx, dy, STEP)
            if self.tick >= expires:
                del self.inputs[connection]
        for code in self.started:
            self.worlds[code].update(STEP)

    def state(self, code):
        return {'type': 'state', 'room': code, 'tick': self.tick, 'players': [
            {'id': p.pid, 'name': p.name, 'cls': p.cls, 'x': round(p.x, 3),
             'y': round(p.y, 3), 'facing': p.facing}
            for p in self.worlds[code].players.values()]}

    def snapshot(self, code):
        players = self.worlds[code].players
        # 字典保留加入顺序，最早仍在线的玩家自动接任房主。
        owner = next(iter(players))
        ready = {pid for peer, (room, pid) in self.members.items() if room == code and peer in self.ready}
        return {'type': 'room', 'room': code, 'owner': owner, 'started': code in self.started,
                'capacity': CAPACITY, 'players': [
                    {'id': p.pid, 'name': p.name, 'cls': p.cls,
                     'slot': self.slots[code, p.pid], 'ready': p.pid == owner or p.pid in ready}
                    for p in players.values()]}
