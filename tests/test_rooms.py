import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import db
from core.protocol import parse_invite

with tempfile.TemporaryDirectory() as tmp, patch.object(db, 'DB_PATH', Path(tmp) / 'test.db'):
    from core.rooms import RoomError, Rooms

CREATE = {'type': 'create', 'name': '勇者', 'cls': 'mage'}


class RoomTests(unittest.TestCase):
    def setUp(self):
        self.rooms = Rooms()
        self.code, self.owner = self.rooms.enter('A', CREATE)
        self.join = dict(CREATE, type='join', room=self.code)

    def test_capacity_retry_and_cleanup(self):
        for peer in 'BCDE':
            self.rooms.enter(peer, self.join)
        with self.assertRaisesRegex(RoomError, 'room_full'):
            self.rooms.enter('F', self.join)
        self.assertNotIn('F', self.rooms.members)
        self.rooms.leave('A')
        self.rooms.enter('F', self.join)
        state = self.rooms.snapshot(self.code)
        self.assertEqual(state['owner'], self.rooms.members['B'][1])
        self.assertEqual(len(state['players']), 5)
        for peer in 'BCDEF':
            self.rooms.leave(peer)
        self.assertFalse(self.rooms.worlds)
        self.assertFalse(self.rooms.members)
        self.assertIsNone(self.rooms.leave('F'))

    def test_duplicate_code_and_isolation(self):
        old = int(self.code) - 100000
        with patch('core.rooms.randbelow', side_effect=[old, (old + 1) % 900000]):
            other, pid = self.rooms.enter('B', CREATE)
        self.assertRegex(other, r'^[1-9][0-9]{5}$')
        self.assertNotEqual(other, self.code)
        self.assertIsNot(self.rooms.worlds[other], self.rooms.worlds[self.code])
        self.rooms.leave('A')
        self.assertEqual(self.rooms.snapshot(other)['owner'], pid)

    def test_invalid_requests_do_not_change_membership(self):
        for peer, msg, reason in [('A', CREATE, 'already_joined'),
                                  ('B', dict(self.join, room='000000'), 'room_not_found'),
                                  ('B', dict(self.join, room=[]), 'room_not_found'),
                                  ('B', dict(CREATE, cls=[]), 'invalid_class'),
                                  ('B', dict(CREATE, name='  '), 'invalid_name')]:
            with self.subTest(reason=reason), self.assertRaisesRegex(RoomError, reason):
                self.rooms.enter(peer, msg)
        self.assertEqual(self.rooms.members, {'A': (self.code, self.owner)})

    def test_invite(self):
        for host in ('127.0.0.1', 'game.example.com'):
            self.assertEqual(parse_invite(f'{host}:23568#123456'), (host, 23568, '123456'))
        for bad in ('host:0#123456', 'host:65536#123456', 'a..b:90#123456', 'host:99#1'):
            with self.assertRaises(ValueError):
                parse_invite(bad)
