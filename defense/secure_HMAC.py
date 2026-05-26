#!/usr/bin/env python3
"""Secure Access Control Server — anti-replay + time window"""

import socket, json, time, threading, hmac, hashlib, requests
from colorama import Fore, init
init(autoreset=True)

HOST, PORT = '127.0.0.1', 7001
DASHBOARD  = 'http://localhost:8080/api/log'
HMAC_KEY = b'SecretACServerKey_2024'

TIME_WINDOW  = 5    # giây
TOKEN_EXPIRY = 60   # giây

CARD_DB = {
    'A1B2C3D4E5': {'owner': 'Nguyen Van A', 'level': 'EMPLOYEE', 'active': True},
    'DEADBEEF01': {'owner': 'Tran Thi B',   'level': 'ADMIN',    'active': True},
    'CAFEBABE02': {'owner': 'Le Van C',      'level': 'GUEST',    'active': True},
}

USED_TOKENS = {}
lock        = threading.Lock()

def log_dashboard(proto, msg, cls):
    try:
        requests.post(DASHBOARD, json={
            't': time.strftime('%H:%M:%S'),
            'proto': proto, 'msg': msg, 'cls': cls
        }, timeout=0.5)
    except:
        pass

def cleanup_tokens():
    now = time.time()
    with lock:
        expired = [k for k, v in USED_TOKENS.items() if now - v > TOKEN_EXPIRY]
        for k in expired:
            del USED_TOKENS[k]

def handle(conn, addr):
    try:
        data = json.loads(conn.recv(512).decode())
        uid  = data.get('uid', '')
        ts   = float(data.get('timestamp', 0))
        now  = time.time()
        # Cap nhat Signature
        received_sig = data.get('signature', '')
        # 1. BƯỚC MỚI: Xác minh chữ ký HMAC-SHA256
        expected_payload = f"{uid}:{ts:.1f}"
        expected_sig = hmac.new(HMAC_KEY, expected_payload.encode(), hashlib.sha256).hexdigest()
        
        # Dùng compare_digest để chống lại timing attack
        if not hmac.compare_digest(expected_sig, received_sig):
            resp = {'status':'DENIED','msg':'Invalid Signature (Tampering detected)'}
            print(f'{Fore.RED}[SECURE AC] BLOCKED: Invalid Signature for UID {uid}')
            conn.send(json.dumps(resp).encode())
            return

        # Kiểm tra 1: time window
        if abs(now - ts) > TIME_WINDOW:
            resp = {'status': 'DENIED', 'msg': f'Timestamp expired (diff={abs(now-ts):.1f}s)'}
            print(f"{Fore.RED}[SECURE AC] TIMESTAMP EXPIRED: {uid}")
            log_dashboard('RFID',
                f'[DEFENSE] TIMESTAMP EXPIRED uid={uid} diff={abs(now-ts):.1f}s',
                'DENIED')
            conn.send(json.dumps(resp).encode())
            return

        # Kiểm tra 2: anti-replay token
        token_key = f'{uid}:{ts:.1f}'
        with lock:
            if token_key in USED_TOKENS:
                resp = {'status': 'DENIED', 'msg': 'Token already used (replay detected)'}
                print(f"{Fore.RED}[SECURE AC] REPLAY DETECTED: {uid}")
                log_dashboard('RFID',
                    f'[DEFENSE] REPLAY BLOCKED uid={uid} token={token_key}',
                    'DENIED')
                conn.send(json.dumps(resp).encode())
                return

        # Kiểm tra 3: card database
        if uid not in CARD_DB or not CARD_DB[uid]['active']:
            resp = {'status': 'DENIED', 'msg': f'UID {uid} not authorized'}
            print(f"{Fore.RED}[SECURE AC] DENIED: {uid}")
            log_dashboard('RFID',
                f'[DEFENSE] DENIED uid={uid} — not in database',
                'DENIED')
        else:
            with lock:
                USED_TOKENS[token_key] = now
            card = CARD_DB[uid]
            resp = {'status': 'GRANTED', 'owner': card['owner'], 'level': card['level']}
            print(f"{Fore.GREEN}[SECURE AC] GRANTED: {card['owner']}")
            log_dashboard('RFID',
                f'[DEFENSE] GRANTED uid={uid} owner={card["owner"]} — token registered',
                'GRANTED')

        conn.send(json.dumps(resp).encode())
        cleanup_tokens()
    except Exception as e:
        print(f'{Fore.RED}[SECURE AC] Error: {e}')
    finally:
        conn.close()

server = socket.socket()
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind((HOST, PORT))
server.listen(10)
print(f'{Fore.GREEN}[SECURE AC] Running @ {HOST}:{PORT} — Anti-replay ENABLED')
log_dashboard('SYSTEM', '[DEFENSE] Secure AC Server started — Anti-replay ENABLED on :7001', 'INFO')

while True:
    c, a = server.accept()
    threading.Thread(target=handle, args=(c, a), daemon=True).start()