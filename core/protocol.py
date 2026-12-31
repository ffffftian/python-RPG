"""每条消息为一行 UTF-8 JSON；邀请码仅用于定位房间。"""
import json
import re

DEFAULT_PORT = 9999
MAX_LINE = 4096


def encode(message):
    return (json.dumps(message, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')


def decode(line):
    if not line.endswith(b'\n') or len(line) > MAX_LINE:
        raise ValueError('invalid_frame')
    message = json.loads(line.decode('utf-8'))
    if not isinstance(message, dict) or not isinstance(message.get('type'), str):
        raise ValueError('invalid_message')
    return message


def valid_input(message):
    # bool 是 int 的子类，方向协议只接受整数。
    return (message.keys() == {'type', 'dx', 'dy'} and message['type'] == 'input'
            and all(type(v) is int and -1 <= v <= 1 for v in (message['dx'], message['dy'])))


def valid_code(code):
    return isinstance(code, str) and re.fullmatch(r'[0-9]{6}', code) is not None


def parse_invite(text):
    match = re.fullmatch(r'([A-Za-z0-9.-]{1,253}):([0-9]{1,5})#([0-9]{6})', text.strip())
    if not match:
        raise ValueError('invalid_invite')
    host, port, code = match.groups()
    if not 1 <= int(port) <= 65535 or any(
            not label or len(label) > 63 or label.startswith('-') or label.endswith('-')
            for label in host.split('.')):
        raise ValueError('invalid_invite')
    return host, int(port), code
