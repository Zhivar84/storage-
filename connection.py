"""Only the Telegram client uses this optional SOCKS endpoint."""
import os

def telegram_proxy():
    host=os.getenv('TELEGRAM_SOCKS_HOST')
    if not host:
        return None
    return ('socks5',host,int(os.getenv('TELEGRAM_SOCKS_PORT','1080')),True)
