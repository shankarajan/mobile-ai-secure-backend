"""Per-user limits. Held in memory, so they apply to one running instance."""

import threading
import time


class Limits:
    def __init__(self, requests_per_minute, tokens_per_day, clock=time.time):
        self.rpm, self.tpd, self.clock = requests_per_minute, tokens_per_day, clock
        self.lock = threading.Lock()
        self.minute, self.day = {}, {}

    def reserve(self, user, tokens):
        """Hold the largest possible cost before the call, so parallel calls cannot overspend."""
        now = self.clock()
        minute, day = int(now // 60), int(now // 86400)
        with self.lock:
            self.minute = {k: v for k, v in self.minute.items() if k[1] == minute}
            self.day = {k: v for k, v in self.day.items() if k[1] >= day - 1}
            calls, used = self.minute.get((user, minute), 0), self.day.get((user, day), 0)
            if calls >= self.rpm:
                return None, "rate limit"
            if used + tokens > self.tpd:
                return None, "daily token limit"
            self.minute[user, minute] = calls + 1
            self.day[user, day] = used + tokens
            return (user, day, tokens), None

    def settle(self, held, actual):
        """Replace the held amount with what the model reported."""
        user, day, tokens = held
        with self.lock:
            if (user, day) in self.day:
                self.day[user, day] += actual - tokens
