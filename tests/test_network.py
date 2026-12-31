import asyncio
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import db
from core.protocol import MAX_LINE, decode, encode

with tempfile.TemporaryDirectory() as tmp, patch.object(db, 'DB_PATH', Path(tmp) / 'test.db'):
    from server import Lobby
    from core.rooms import INPUT_TICKS, RoomError, Rooms
    from core.world import STEP

CREATE = {'type': 'create', 'name': '小剑士', 'cls': 'knight'}


async def receive(reader, *, movement=False):
    # 房间控制消息和周期快照共用一条 TCP 流。
    async with asyncio.timeout(2):
        while True:
            message = decode(await reader.readline())
            if (message['type'] == 'state') == movement:
                return message


def direction(dx, dy):
    return {'type': 'input', 'dx': dx, 'dy': dy}


class NetworkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.lobby = Lobby()
        server = await self.lobby.listen('127.0.0.1', 0)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        self.address = server.sockets[0].getsockname()

    async def connect(self):
        reader, writer = await asyncio.open_connection(*self.address)
        self.addAsyncCleanup(writer.wait_closed)
        self.addCleanup(writer.close)
        return reader, writer

    async def test_split_chinese_and_combined_frames(self):
        reader, writer = await self.connect()
        data = encode(CREATE)
        cut = data.index('小'.encode()) + 1
        writer.write(data[:cut])
        await writer.drain()
        await asyncio.sleep(.01)
        writer.write(data[cut:] + encode({'type': 'ping'}))
        self.assertEqual((await receive(reader))['type'], 'joined')
        self.assertEqual((await receive(reader))['players'][0]['name'], '小剑士')
        self.assertEqual(await receive(reader), {'type': 'pong'})

    async def test_disconnect_transfer_leave_and_rejoin(self):
        a, first = await self.connect()
        b, second = await self.connect()
        first.write(encode(CREATE))
        code = (await receive(a))['room']
        await receive(a)
        join = encode(dict(CREATE, type='join', room=code))
        second.write(join)
        pid = (await receive(b))['id']
        self.assertEqual(await receive(a), await receive(b))
        first.close()
        state = await receive(b)
        self.assertEqual(state['owner'], pid)
        self.assertEqual(len(state['players']), 1)
        second.write(encode({'type': 'leave'}) + join)
        self.assertEqual(await receive(b), {'type': 'left'})
        self.assertEqual((await receive(b))['code'], 'room_not_found')
        self.assertFalse(self.lobby.rooms.worlds)

    async def test_bad_frames_are_rejected(self):
        for frame in (b'[]\n', b'\xff\n', b'{\n', b'x' * (MAX_LINE + 1)):
            reader, writer = await self.connect()
            writer.write(frame)
            self.assertEqual((await receive(reader))['code'], 'bad_frame')
            self.assertEqual(await asyncio.wait_for(reader.read(), 2), b'')

    async def test_concurrent_joins_limit_and_retry(self):
        a, first = await self.connect()
        first.write(encode(CREATE))
        code = (await receive(a))['room']
        await receive(a)
        clients = [await self.connect() for _ in range(5)]
        join = encode(dict(CREATE, type='join', room=code))
        for _, writer in clients:
            writer.write(join)
        replies = [await receive(reader) for reader, _ in clients]
        self.assertEqual(sum(r['type'] == 'joined' for r in replies), 4)
        rejected = replies.index({'type': 'error', 'code': 'room_full'})
        reader, writer = clients[rejected]
        first.write(encode({'type': 'leave'}))
        for _ in range(4):
            self.assertEqual((await receive(a))['type'], 'room')
        self.assertEqual((await receive(a))['type'], 'left')
        writer.write(join)
        self.assertEqual((await receive(reader))['type'], 'joined')
        self.assertEqual(len((await receive(reader))['players']), 5)

    async def test_five_clients_share_motion_but_not_other_room(self):
        clients = [await self.connect() for _ in range(5)]
        code = None
        for reader, writer in clients:
            writer.write(encode(CREATE if code is None else dict(CREATE, type='join', room=code)))
            code = (await receive(reader))['room']
        other, writer = await self.connect()
        writer.write(encode(dict(CREATE, name='旁观者')))
        other_code = (await receive(other))['room']
        for reader, peer in clients[1:]:
            peer.write(encode({'type': 'ready', 'value': True}) + encode({'type': 'ping'}))
            while (await receive(reader))['type'] != 'pong':
                pass
        for peer in (clients[0][1], writer):
            peer.write(encode({'type': 'start'}))
        first = await receive(clients[-1][0], movement=True)
        self.assertEqual(len({(p['x'], p['y']) for p in first['players']}), 5)
        for _, peer in clients:
            peer.write(encode(direction(1, 0)))
        async with asyncio.timeout(3):
            while True:
                moved = await receive(clients[-1][0], movement=True)
                if all(p['x'] > old['x'] for p, old in zip(moved['players'], first['players'])):
                    break
            for reader, _ in clients[:-1]:
                while True:
                    state = await receive(reader, movement=True)
                    if state['tick'] >= moved['tick']:
                        self.assertEqual(state, moved)
                        break
        self.assertEqual(moved['room'], code)
        following = await receive(clients[-1][0], movement=True)
        self.assertEqual(following['tick'] - moved['tick'], 3)
        isolated = await receive(other, movement=True)
        self.assertEqual(isolated['room'], other_code)
        self.assertEqual([p['name'] for p in isolated['players']], ['旁观者'])
        self.assertEqual(isolated['players'][0]['x'], first['players'][0]['x'])

    async def test_bad_input_and_explicit_stop(self):
        reader, writer = await self.connect()
        writer.write(encode(direction(1, 0)))
        self.assertEqual((await receive(reader))['code'], 'not_joined')
        writer.write(encode(CREATE))
        await receive(reader)
        await receive(reader)
        writer.write(encode({'type': 'start'}))
        self.assertTrue((await receive(reader))['started'])
        for bad in (direction(True, 0), direction(1.0, 0), direction(0, -2), direction([], 1),
                    dict(direction(1, 0), x=999), dict(direction(1, 0), id=2), {'type': 'input'}):
            writer.write(encode(bad))
            self.assertEqual((await receive(reader))['code'], 'invalid_input')
        writer.write(encode(direction(0, 1)))
        async with asyncio.timeout(2):
            while (await receive(reader, movement=True))['players'][0]['facing'] != [0, 1]:
                pass
        writer.write(encode(direction(0, 0)) + encode({'type': 'ping'}))
        self.assertEqual(await receive(reader), {'type': 'pong'})
        stopped = await receive(reader, movement=True)
        again = await receive(reader, movement=True)
        self.assertEqual(stopped['players'], again['players'])


class MovementTests(unittest.TestCase):
    def setUp(self):
        self.rooms = Rooms()
        self.code, self.pid = self.rooms.enter('A', CREATE)
        self.world = self.rooms.worlds[self.code]
        self.player = self.world.players[self.pid]

    def test_class_speed_and_input_expiry(self):
        _, pid = self.rooms.enter('B', dict(CREATE, type='join', room=self.code, cls='archer'))
        self.rooms.manage('B', {'type': 'ready', 'value': True})
        self.rooms.manage('A', {'type': 'start'})
        archer = self.world.players[pid]
        self.assertNotEqual(archer.speed, self.player.speed)
        before = [p.x for p in (self.player, archer)]
        for _ in range(100):
            self.rooms.set_input('A', direction(1, 0))
        self.rooms.set_input('B', direction(1, 0))
        for _ in range(INPUT_TICKS + 2):
            self.rooms.step()
        for p, x in zip((self.player, archer), before):
            self.assertAlmostEqual(p.x - x, p.speed * STEP * INPUT_TICKS)
        self.assertFalse(self.rooms.inputs)
        self.assertAlmostEqual(self.world.elapsed, (INPUT_TICKS + 2) * STEP)

    def test_diagonal_turn_and_leave(self):
        self.rooms.manage('A', {'type': 'start'})
        start = self.player.x, self.player.y
        self.rooms.set_input('A', direction(-1, -1))
        self.rooms.step()
        self.assertAlmostEqual(math.dist(start, (self.player.x, self.player.y)), self.player.speed * STEP)
        for component in self.player.facing:
            self.assertAlmostEqual(component, -math.sqrt(.5))
        self.rooms.leave('A')
        self.rooms.enter('A', CREATE)
        self.rooms.step()
        self.assertFalse(self.rooms.inputs)

    def test_collision_and_blocked_spawn(self):
        self.rooms.manage('A', {'type': 'start'})
        for _ in range(120):
            self.rooms.set_input('A', direction(0, -1))
            self.rooms.step()
            self.assertTrue(self.world._free(self.player.x, self.player.y, self.player.size))
        y = self.player.y
        self.rooms.step()
        self.assertEqual(self.player.y, y)
        self.rooms.started.clear()
        with patch.object(self.world, '_free', return_value=False):
            with self.assertRaisesRegex(RoomError, 'spawn_blocked'):
                self.rooms.enter('B', dict(CREATE, type='join', room=self.code))
        self.assertNotIn('B', self.rooms.members)
