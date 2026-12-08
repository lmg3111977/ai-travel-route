"""로그 설정(L2 운영 감시).

- Cloud Run(환경변수 K_SERVICE가 있음): 표준 출력에 JSON 한 줄씩. `severity`·`message`는 Cloud Logging 특수 필드,
  `logger`·`rec_id`는 jsonPayload에 남는다(로그 탐색기에서 `jsonPayload.rec_id="…"`로 거름).
  ERROR 이상은 Error Reporting 형식(`@type` ReportedErrorEvent + serviceContext)으로 쓰고, 예외면 파이썬 스택을
  message 뒤에 붙인다 — 스택 없는 ERROR(매일 작업 실패 등)도 Error Reporting에 잡힌다.
- 로컬: 사람이 읽는 한 줄 형식.
- 두 형식 모두 마지막에 비밀(환경변수의 키·DB 주소와 그 비밀번호, postgres 주소 모양)과 요청의 note·Turnstile 토큰을
  [REDACTED]로 바꾼다. 요청 값은 contextvar(`bind_request`)로 넘긴다.
"""
import contextlib
import contextvars
import json
import logging
import os
import re
import sys
from urllib.parse import urlparse

REC_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar("rec_id", default=None)
REQUEST_SECRETS: contextvars.ContextVar[tuple[str, ...]] = contextvars.ContextVar("request_secrets", default=())

SECRET_ENV = ("ANTHROPIC_API_KEY", "GOOGLE_MAPS_SERVER_KEY", "DATABASE_URL", "TURNSTILE_SECRET", "JOB_SECRET",
              "VOYAGE_API_KEY")
ERROR_EVENT_TYPE = "type.googleapis.com/google.devtools.clouderrorreporting.v1beta1.ReportedErrorEvent"
REDACTED = "[REDACTED]"
MIN_SECRET_LEN = 3  # 이보다 짧은 값은 가리면 로그 전체가 망가진다(note 한두 글자는 감수)
_PG_URL = re.compile(r"postgres(?:ql)?://\S+")


def env_secrets(env) -> tuple[str, ...]:
    out = []
    for name in SECRET_ENV:
        v = (env.get(name) or "").strip()
        if v:
            out.append(v)
            if name == "DATABASE_URL":
                pw = urlparse(v).password
                if pw:
                    out.append(pw)
    return tuple(out)


def bind_request(rec_id: str | None = None, secrets: tuple[str | None, ...] = ()) -> None:
    """지금 컨텍스트(요청·작업)에 rec_id와 로그에서 가릴 요청 값을 붙인다. 새 컨텍스트 안에서 부를 것."""
    if rec_id is not None:
        REC_ID.set(rec_id)
    REQUEST_SECRETS.set(tuple(s for s in secrets if s))


@contextlib.contextmanager
def request_scope(rec_id: str | None = None, secrets: tuple[str | None, ...] = ()):
    """await로 이어지는 한 요청 처리 동안만 붙였다가 되돌린다(keep-alive 연결의 다음 요청으로 새지 않게)."""
    t1 = REC_ID.set(rec_id)
    t2 = REQUEST_SECRETS.set(tuple(s for s in secrets if s))
    try:
        yield
    finally:
        REC_ID.reset(t1)
        REQUEST_SECRETS.reset(t2)


class _Scrub(logging.Formatter):
    def __init__(self, secrets: tuple[str, ...], fmt: str | None = None) -> None:
        super().__init__(fmt)
        self.secrets = secrets

    def scrub(self, text: str) -> str:
        text = _PG_URL.sub(REDACTED, text)
        # 긴 값부터: DB 주소를 비밀번호보다 먼저 가린다
        for s in sorted({*self.secrets, *REQUEST_SECRETS.get()}, key=len, reverse=True):
            if len(s) >= MIN_SECRET_LEN:
                text = text.replace(s, REDACTED)
        return text


class PlainFormatter(_Scrub):
    def __init__(self, secrets: tuple[str, ...] = ()) -> None:
        super().__init__(secrets, "%(levelname)s %(name)s%(rec)s: %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        rec_id = REC_ID.get()
        record.rec = f" [{rec_id}]" if rec_id else ""
        return self.scrub(super().format(record))


class CloudJsonFormatter(_Scrub):
    def __init__(self, secrets: tuple[str, ...] = (), service: str = "api", version: str = "") -> None:
        super().__init__(secrets)
        self.service, self.version = service, version

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        if record.exc_info:
            message += "\n" + self.formatException(record.exc_info)
        elif record.stack_info:
            message += "\n" + self.formatStack(record.stack_info)
        entry: dict = {"severity": record.levelname, "message": self.scrub(message), "logger": record.name}
        if (rec_id := REC_ID.get()) is not None:
            entry["rec_id"] = rec_id
        if record.levelno >= logging.ERROR:
            entry["@type"] = ERROR_EVENT_TYPE
            entry["serviceContext"] = {"service": self.service, **({"version": self.version} if self.version else {})}
            entry["context"] = {"reportLocation": {"filePath": record.pathname, "lineNumber": record.lineno,
                                                   "functionName": record.funcName}}
        return json.dumps(entry, ensure_ascii=False)


def setup(env=os.environ) -> None:
    """루트 로거 하나에 처리기를 달고, uvicorn 로거도 그쪽으로 보낸다(Cloud Run에서 여러 줄 텍스트가 줄마다 갈라지지 않게).
    Cloud Run에서는 uvicorn 접근 로그를 끈다(Cloud Run 요청 로그가 이미 있고, 접근 로그에는 IP가 들어간다)."""
    secrets = env_secrets(env)
    cloud = bool(env.get("K_SERVICE"))
    handler = logging.StreamHandler(sys.stdout if cloud else sys.stderr)
    handler.setFormatter(CloudJsonFormatter(secrets, env.get("K_SERVICE", "api"), env.get("K_REVISION", ""))
                         if cloud else PlainFormatter(secrets))
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
    if cloud:
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
