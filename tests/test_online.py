import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import db

with tempfile.TemporaryDirectory() as tmp, patch.object(db, 'DB_PATH', Path(tmp) / 'test.db'):
    from core.rooms import RoomError, Rooms
    from server import Lobby

try:
    import pygame as pg
except ImportError:
    pg = None


class LobbyRules(unittest.TestCase):
    def setUp(self):
        self.rooms = Rooms()
        self.create = dict(type='create', name='小剑士', cls='knight')
        self.code, self.owner = self.rooms.enter('a', self.create)
        self.join = dict(self.create, type='join', room=self.code)
        _, self.guest = self.rooms.enter('b', self.join)

    def test_permission_and_start_gate(self):
        for peer, action, reason in [('b',dict(type='kick',id=self.owner),'owner_only'),
                                     ('a',dict(type='kick',id=self.owner),'invalid_target'),
                                     ('a',dict(type='kick',id=True),'invalid_target'),
                                     ('b',dict(type='start'),'owner_only'),
                                     ('a',dict(type='start'),'not_ready'),
                                     ('b',dict(type='ready',value=1),'invalid_ready')]:
            with self.assertRaisesRegex(RoomError,reason):
                self.rooms.manage(peer,action)
        with self.assertRaisesRegex(RoomError,'not_started'):
            self.rooms.set_input('a',dict(type='input',dx=1,dy=0))
        self.rooms.manage('b',dict(type='ready',value=True))
        self.rooms.manage('b',dict(type='ready',value=False))
        with self.assertRaisesRegex(RoomError,'not_ready'):
            self.rooms.manage('a',dict(type='start'))
        self.rooms.manage('b',dict(type='ready',value=True))
        self.rooms.manage('a',dict(type='start'))
        with self.assertRaisesRegex(RoomError,'in_game'):
            self.rooms.enter('c',self.join)
        self.rooms.leave('a')
        self.rooms.leave('b')
        self.assertFalse(self.rooms.slots or self.rooms.ready or self.rooms.started)

    def test_kick_and_stable_slots(self):
        self.rooms.enter('c',self.join)
        self.rooms.manage('b',dict(type='ready',value=True))
        self.assertEqual(self.rooms.manage('a',dict(type='kick',id=self.guest)),(self.code,'b'))
        self.rooms.enter('b',self.join)
        team = self.rooms.snapshot(self.code)['players']
        self.assertEqual([p['slot'] for p in team],[0,2,1])
        self.assertFalse(team[-1]['ready'])
        self.rooms.leave('a')
        self.assertEqual(self.rooms.snapshot(self.code)['owner'],team[1]['id'])
        self.rooms.manage('c',dict(type='kick',id=team[-1]['id']))

    def test_directory_pages(self):
        for i in range(6):
            self.rooms.enter(i,self.create)
        self.assertEqual(len(self.rooms.directory(0)['rooms']),5)
        self.assertEqual(len(self.rooms.directory(1)['rooms']),2)
        self.assertEqual(self.rooms.directory(1)['online'],8)


@unittest.skipIf(pg is None, '需要 pygame')
class OnlineFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from client import fonts, online
        self.ui = online
        self.enterContext(patch.dict('os.environ', {'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'}))
        fonts._FONTS.clear()
        pg.init()
        self.addCleanup(pg.quit)
        self.addCleanup(fonts._FONTS.clear)
        self.screen = pg.display.set_mode(online.SIZE)
        self.lobby = Lobby()
        server = await self.lobby.listen('127.0.0.1',0)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        self.enterContext(patch.object(online.settings,'endpoint','127.0.0.1:'+str(server.sockets[0].getsockname()[1])))
        self.clients = []

    def client(self, name, choice):
        ui = self.ui.Online(name)
        ui.action(('choice',choice))
        self.clients.append(ui)
        self.addCleanup(ui.link.close)
        return ui

    async def until(self, condition):
        async with asyncio.timeout(5):
            while True:
                for ui in self.clients:
                    ui.update()
                if condition():
                    return
                await asyncio.sleep(.01)

    async def test_click_join_and_escape(self):
        ui = self.client('小勇者',0)
        await self.until(lambda: ui.connected)
        ui.view.draw(self.screen,ui,0,(0,0))
        ui.event(pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=(670,590)))
        self.assertEqual(ui.dialog,'create')
        ui.view.draw(self.screen,ui,0,(0,0))
        ui.event(pg.event.Event(pg.KEYDOWN,key=pg.K_RETURN))
        await self.until(lambda: ui.room)
        self.assertEqual(ui.room['owner'],ui.pid)
        ui.event(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE))
        await self.until(lambda: not ui.room)
        self.assertEqual(ui.event(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE)), 'back')

    async def test_real_room_kick_start_and_move(self):
        host = self.client('小勇者',0)
        guest = self.client('星河',1)
        await self.until(lambda: host.connected and guest.connected)
        host.action('create')
        host.action('confirm')
        await self.until(lambda: host.room)
        code = host.room['room']
        guest.action('refresh')
        await self.until(lambda: guest.rooms)
        guest.action(('enter',code))
        guest.action('confirm')
        await self.until(lambda: guest.room and len(host.room['players'])==2)
        host.view.draw(self.screen,host,0,(0,0))
        entry = self.screen.copy()
        host.view.draw(self.screen,host,1.5,(0,0))
        self.assertEqual(host.view.arrivals[guest.pid], 0)
        area = pg.Rect(415,350,72,99)
        self.assertNotEqual(pg.image.tobytes(entry.subsurface(area),'RGB'),
                            pg.image.tobytes(self.screen.subsurface(area),'RGB'))
        host.action(('kick',guest.pid))
        host.action('cancel')
        self.assertEqual(len(host.room['players']),2)
        host.action(('kick',guest.pid))
        host.action('confirm')
        await self.until(lambda: guest.room is None and len(host.room['players'])==1)
        self.assertIn('移出',guest.notice)
        guest.action('join')
        guest.fields[1] = host.endpoint+'#'+code
        guest.action('confirm')
        await self.until(lambda: guest.room)
        guest.action('go')
        await self.until(lambda: host.room['players'][1]['ready'])
        host.action('go')
        await self.until(lambda: guest.world and guest.world.players and host.world and host.world.players)
        self.assertEqual(set(host.world.players),{1,3})
        x = host.world.players[3].x
        guest.event(pg.event.Event(pg.KEYDOWN,key=self.ui.settings.keys['right']))
        await self.until(lambda: host.world.players[3].x > x)
        guest.event(pg.event.Event(pg.WINDOWFOCUSLOST))
        await self.until(lambda: not self.lobby.rooms.inputs)
        guest.action('exit')
        await self.until(lambda: not guest.room and len(host.world.players)==1)
