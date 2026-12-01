from hashlib import pbkdf2_hmac
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic


ADMIN_USERNAME = "encoreadmin"
PASSWORD_SALT = bytes.fromhex("87b46e4448483d6d64a930359ca3f8b5")
PASSWORD_DIGEST = bytes.fromhex("af929baf14e4dcdf785fca3e2f0b309aad0df1045689a008f7c12c79d8baa599")
SESSION_COOKIE = "screen_clock_admin"
SESSION_SECONDS = 8 * 60 * 60


def valid_credentials(username, password):
    digest = pbkdf2_hmac("sha256", password.encode("utf-8"), PASSWORD_SALT, 600_000)
    return compare_digest(digest, PASSWORD_DIGEST) and username == ADMIN_USERNAME


class LoginThrottled(Exception):
    pass


class AdminSessions:
    def __init__(self):
        self._sessions = {}
        self._attempts = {}
        self._lock = Lock()

    def login(self, username, password, address, previous_token):
        now = monotonic()
        with self._lock:
            self._attempts = {ip: entry for ip, entry in self._attempts.items() if entry[1] > now}
            count, until = self._attempts.get(address, (0, now + 60))
            if count >= 10:
                raise LoginThrottled
            self._attempts[address] = (count + 1, until)

        if not valid_credentials(username, password):
            return None
        token = token_urlsafe(32)
        with self._lock:
            self._attempts.pop(address, None)
            self._sessions = {key: end for key, end in self._sessions.items() if end > now}
            self._sessions.pop(previous_token, None)
            self._sessions[token] = now + SESSION_SECONDS
        return token

    def active(self, token):
        with self._lock:
            expires = self._sessions.get(token)
            return expires is not None and monotonic() < expires

    def logout(self, token):
        with self._lock:
            self._sessions.pop(token, None)
