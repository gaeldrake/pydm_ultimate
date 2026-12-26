"""PyDM Ultimate v4.2 — Briques communes aux moteurs."""
import asyncio
import threading
import time


class Throttle:
    """Limiteur de débit GLOBAL (partagé entre tous les moteurs).

    Lit la configuration à chaque appel : un changement de limite dans
    les Paramètres est appliqué immédiatement.
    """
    BURST = 0.25   # secondes de crédit

    def __init__(self, config):
        self.config = config
        self._next = 0.0
        self._lock = threading.Lock()

    def _delay(self, nbytes: int) -> float:
        if not self.config.get("speed_limit_enabled"):
            return 0.0
        kbps = self.config.get("speed_limit_kbps", 0) or 0
        if kbps <= 0:
            return 0.0
        rate = kbps * 1024.0
        with self._lock:
            now = time.monotonic()
            self._next = max(self._next, now - self.BURST) + nbytes / rate
            return max(0.0, self._next - now)

    async def wait(self, nbytes: int):
        d = self._delay(nbytes)
        if d > 0.002:
            await asyncio.sleep(d)

    def wait_sync(self, nbytes: int):
        d = self._delay(nbytes)
        if d > 0.002:
            time.sleep(d)


class SpeedMeter:
    """Vitesse lissée sur ~3 s."""
    def __init__(self):
        from collections import deque
        self._w = deque(maxlen=14)

    def update(self, total_bytes: int):
        now = time.monotonic()
        self._w.append((now, total_bytes))
        t0, b0 = self._w[0]
        return (total_bytes - b0) / (now - t0) if now > t0 else 0.0
