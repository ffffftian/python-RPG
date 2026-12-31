# -*- coding: utf-8 -*-
"""阶段1原型 - 服务器
职责：管理玩家连接，按 20Hz 把玩家位置积分并向房间内所有人广播状态快照。
运行：python server.py
"""
import socket          # 网络通信库（TCP/UDP）
import threading       # 多线程库
import json            # JSON 序列化/反序列化
import time            # 时间相关

HOST = '0.0.0.0'   # 监听所有网卡（允许局域网其他电脑连入）
PORT = 9999        # 端口号
TICK = 0.05        # 一个 tick 的时间：0.05 秒 = 每秒 20 次（20Hz）
SPEED = 200        # 玩家移动速度：像素/秒
MAP_W, MAP_H = 800, 600   # 地图尺寸（原型阶段=窗口大小）
RADIUS = 16        # 玩家圆的半径（边界限制用）

players = {}                 # 玩家表：id -> {'name','x','y','dx','dy','conn'}
lock = threading.Lock()      # 互斥锁：防止多线程同时改 players 出错
next_id = 1                  # 下一个分配的玩家编号


def send_json(conn, obj):
    """把字典序列化成 JSON 文本发送；以换行符 '\\n' 作为一条消息的结尾标记"""
    data = json.dumps(obj) + '\n'
    conn.sendall(data.encode('utf-8'))   # encode: 字符串 -> 字节串，网络只传字节


def handle_client(conn, addr):
    """每个客户端分配一个线程：循环收消息，更新该玩家的输入方向"""
    global next_id
    player_id = None
    buf = ''   # 接收缓冲区：处理"粘包"（两条消息被合并成一次到达）
    try:
        while True:
            data = conn.recv(4096).decode('utf-8')   # 最多收 4096 字节，decode: 字节串 -> 字符串
            if not data:      # 收到空 = 对方关闭了连接
                break
            buf += data
            while '\n' in buf:                       # 缓冲区里可能有完整的多条消息
                line, buf = buf.split('\n', 1)       # 从第一个换行处切开，只切一次
                if not line.strip():
                    continue
                msg = json.loads(line)               # JSON 文本 -> 字典
                if msg['type'] == 'join':            # 新玩家加入
                    with lock:                       # with: 进入时加锁，离开时自动解锁
                        player_id = next_id
                        next_id += 1
                        players[player_id] = {
                            'name': msg['name'], 'x': 400, 'y': 300,
                            'dx': 0, 'dy': 0, 'conn': conn,
                        }
                    print(f'[加入] {msg["name"]} id={player_id} 来自 {addr}')
                elif msg['type'] == 'input' and player_id is not None:
                    with lock:
                        p = players.get(player_id)   # get: 取不到返回 None 而不报错
                        if p:
                            p['dx'] = msg['dx']      # 只存方向，位置由服务器统一积分
                            p['dy'] = msg['dy']
    except (ConnectionError, json.JSONDecodeError):
        pass   # 网络断开或收到坏消息，走下面的清理流程
    finally:    # 不管正常/异常退出都会执行
        with lock:
            if player_id in players:
                print(f'[离开] {players[player_id]["name"]}')
                del players[player_id]
        conn.close()


def game_loop():
    """游戏主循环（独立线程）：每 0.05 秒积分一次位置，并广播快照给所有人"""
    last = time.time()
    while True:
        time.sleep(TICK)
        now = time.time()
        dt = now - last          # 真实经过的时间（秒），积分用
        last = now
        with lock:
            # 位置积分：新位置 = 旧位置 + 方向 * 速度 * 时间
            for p in players.values():
                p['x'] += p['dx'] * SPEED * dt
                p['y'] += p['dy'] * SPEED * dt
                # 边界钳制（clamp）：把坐标限制在地图内，圆心最少离边缘一个半径
                p['x'] = max(RADIUS, min(MAP_W - RADIUS, p['x']))
                p['y'] = max(RADIUS, min(MAP_H - RADIUS, p['y']))
            # 组装快照（只发必要字段，不带 conn 连接对象）
            snapshot = {'type': 'state', 'players': {
                pid: {'name': p['name'], 'x': round(p['x']), 'y': round(p['y'])}
                for pid, p in players.items()}}
            conns = [p['conn'] for p in players.values()]
        # 发送放在锁外，避免网络阻塞时拖慢整个服务器
        for c in conns:
            try:
                send_json(c, snapshot)
            except OSError:
                pass   # 发送失败的连接由 handle_client 的 finally 负责移除


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)   # 创建 TCP 套接字
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1) # 重启时端口可立即复用
    srv.bind((HOST, PORT))    # 绑定地址和端口
    srv.listen(8)             # 开始监听，等待队列最多 8 个
    print(f'服务器启动 {HOST}:{PORT}，等待玩家连接...')
    threading.Thread(target=game_loop, daemon=True).start()   # daemon=True: 主线程退出时它跟着退出
    while True:
        conn, addr = srv.accept()     # 阻塞等待，直到有客户端连入
        threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()


if __name__ == '__main__':   # 直接运行本文件时才执行 main，被 import 时不执行
    main()
