"""TCP 房间服务器。默认只监听本机；旧圆点演示见 prototype_server.py。"""
import argparse
import asyncio

from core.protocol import DEFAULT_PORT, MAX_LINE, decode, encode
from core.rooms import RoomError, Rooms
from core.world import MAX_STEPS, STEP

STATE_INTERVAL = 3


class Lobby:
    def __init__(self):
        self.rooms = Rooms()

    def broadcast(self, code, *, movement=False):
        if code not in self.rooms.worlds:
            return
        data = encode(self.rooms.state(code) if movement else self.rooms.snapshot(code))
        for peer, (room, _) in self.rooms.members.items():
            if room == code and not peer.is_closing():
                if peer.transport.get_write_buffer_size() > 65536:
                    peer.close()
                else:
                    peer.write(data)

    def dispatch(self, writer, message):
        kind = message['type']
        if kind in ('create', 'join'):
            code, pid = self.rooms.enter(writer, message)
            writer.write(encode({'type': 'joined', 'room': code, 'id': pid}))
            self.broadcast(code)
        elif kind == 'list':
            writer.write(encode(self.rooms.directory(message.get('page', 0))))
        elif kind in ('ready', 'kick', 'start'):
            code, removed = self.rooms.manage(writer, message)
            if removed is not None:
                removed.write(encode({'type': 'kicked'}))
            self.broadcast(code)
        elif kind == 'input':
            self.rooms.set_input(writer, message)
        elif kind == 'leave':
            code = self.rooms.leave(writer)
            if code is None:
                raise RoomError('not_joined')
            writer.write(encode({'type': 'left'}))
            self.broadcast(code)
        elif kind == 'ping':
            writer.write(encode({'type': 'pong'}))
        else:
            raise RoomError('unknown_type')

    async def handle(self, reader, writer):
        try:
            while True:
                try:
                    line = await asyncio.wait_for(reader.readline(), 60)
                    if not line:
                        break
                    message = decode(line)
                except (ValueError, RecursionError):
                    writer.write(encode({'type': 'error', 'code': 'bad_frame'}))
                    break
                try:
                    self.dispatch(writer, message)
                except RoomError as error:
                    writer.write(encode({'type': 'error', 'code': str(error)}))
                await asyncio.wait_for(writer.drain(), 5)
        except OSError:
            pass
        finally:
            writer.close()
            self.broadcast(self.rooms.leave(writer))

    async def listen(self, host, port):
        server = await asyncio.start_server(self.handle, host, port, limit=MAX_LINE)
        loop = asyncio.get_running_loop()

        def advance(deadline):
            if not server.is_serving():
                return
            now = loop.time()
            # 按绝对时刻调度，卡顿时限制追帧，避免长时间阻塞网络事件。
            steps = min(MAX_STEPS, 1 + int(max(0, now - deadline) / STEP))
            for _ in range(steps):
                self.rooms.step()
                if self.rooms.tick % STATE_INTERVAL == 0:
                    for code in self.rooms.started:
                        self.broadcast(code, movement=True)
            deadline += steps * STEP
            if deadline <= now:
                deadline = now + STEP
            loop.call_at(deadline, advance, deadline)

        first = loop.time() + STEP
        loop.call_at(first, advance, first)
        return server


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('端口范围为 1 至 65535')
    async with await Lobby().listen(args.host, args.port) as server:
        print(f'房间服务器已启动：{args.host}:{args.port}')
        await server.serve_forever()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
