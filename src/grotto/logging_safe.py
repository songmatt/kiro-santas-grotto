import json
import logging
import re
import sys

_ID = re.compile(r"NP-[0-9]{6}")
_FIELDS = ("event", "shop", "outcome", "reason", "order_id", "error")


class _Logger:
    def __init__(self):
        self._log = logging.getLogger("grotto")
        self._log.setLevel(logging.INFO)
        if not self._log.handlers:
            self._log.addHandler(logging.StreamHandler(sys.stdout))
        self.sink = lambda line: self._log.info(line)

    def _emit(self, level, fields):
        out = {"level": level}
        for key in _FIELDS:
            if key in fields:
                value = fields[key]
                out[key] = _ID.sub("[redacted]", value) if isinstance(value, str) else value
        self.sink(json.dumps(out))

    def info(self, fields):
        self._emit("info", fields)

    def error(self, fields):
        self._emit("error", fields)


logger = _Logger()
