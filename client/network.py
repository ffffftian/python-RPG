"""网络线程只处理字节流，所有 Pygame 操作留在主线程。"""
import queue
import select
import socket
import threading
import time

from core.protocol import MAX_LINE, decode, encode


class Connection:
    def __init__(self, host, port):
        self.inbox = queue.Queue(maxsize=256)
        self.outbox = queue.Queue(maxsize=128)
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(host, port), daemon=True)
        self.thread.start()

    def send(self, kind, **fields):
        try:
            self.outbox.put_nowait(encode(dict(type=kind, **fields)))
        except queue.Full:
            self.close()

    def close(self):
        self.closed.set()

    def poll(self):
        while True:
            try:
                yield self.inbox.get_nowait()
            except queue.Empty:
                return

    def _run(self, host, port):
        try:
            with socket.create_connection((host, port), timeout=4) as sock:
                sock.settimeout(3)
                self.inbox.put_nowait({'type': 'connected'})
                buf = bytearray()
                last = time.monotonic()
                while not self.closed.is_set():
                    while not self.outbox.empty():
                        sock.sendall(self.outbox.get_nowait())
                    if time.monotonic() - last > 12:
                        break
                    if not select.select([sock], [], [], .01)[0]:
                        continue
                    data = sock.recv(8192)
                    if not data:
                        break
                    buf.extend(data)
                    while b'\n' in buf:
                        end = buf.index(10) + 1
                        self.inbox.put_nowait(decode(buf[:end]))
                        del buf[:end]
                        last = time.monotonic()
                    if len(buf) >= MAX_LINE:
                        break
        except (OSError, ValueError, RecursionError, queue.Full):
            pass
        finally:
            self.closed.set()
