"""Interactive setup for one private installation."""
import os
from getpass import getpass
from pathlib import Path
from argon2 import PasswordHasher
from dotenv import set_key

os.umask(0o077)
os.chdir(Path(__file__).resolve().parent)
config = Path('.env')
if not config.exists():
    config.write_text(Path('.env.example').read_text())
config.chmod(0o600)
password = getpass('New site password (12+ characters): ')
if len(password) < 12 or password != getpass('Repeat: '):
    raise SystemExit('Too short or passwords differ')
set_key(config, 'PASSWORD_HASH', PasswordHasher().hash(password))
print('Password saved. Restart the server to apply.')
