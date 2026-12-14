"""경로, 설정 파일, 인증키 로딩을 한곳에서 처리한다.

인증키 규칙 (CLAUDE.md 2장)
- 인증키는 환경변수 DATA_GO_KR_SERVICE_KEY에서만 읽는다.
- 로컬 편의를 위해 프로젝트 루트의 .env(.gitignore 대상)가 있으면 그 값으로 환경변수를 채운다.
  이미 설정된 환경변수가 있으면 덮어쓰지 않는다.
- 로그·예외 메시지에 키가 섞이지 않도록 mask_secret()과 SecretMaskFilter를 쓴다.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
DOCS_DIR = ROOT / "docs"
LOG_DIR = ROOT / "logs"
APP_DATA_DIR = ROOT / "app" / "public" / "data"

KEY_ENV = "DATA_GO_KR_SERVICE_KEY"

# 한국 표준시 (서머타임 없음)
KST = timezone(timedelta(hours=9), name="KST")


def now_kst() -> datetime:
    return datetime.now(KST)


def load_dotenv(path: Path | None = None) -> None:
    """.env 파일의 KEY=VALUE 줄을 읽어, 아직 없는 환경변수만 채운다."""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name and value and name not in os.environ:
            os.environ[name] = value


def get_service_key() -> str | None:
    """인증키를 돌려준다. 없으면 None."""
    load_dotenv()
    key = os.environ.get(KEY_ENV, "").strip()
    return key or None


def mask_secret(text: str) -> str:
    """문자열에 섞인 인증키(원문·URL 인코딩 형태)와 serviceKey=... 값을 *** 로 가린다."""
    text = str(text)
    key = os.environ.get(KEY_ENV, "").strip()
    if key:
        text = text.replace(key, "***")
        encoded = quote(key, safe="")
        if encoded != key:
            text = text.replace(encoded, "***")
    return re.sub(r"(serviceKey=)[^&\s'\"]+", r"\1***", text, flags=re.IGNORECASE)


class SecretMaskFilter(logging.Filter):
    """로그 레코드를 출력하기 전에 인증키를 가린다."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_secret(record.getMessage())
        record.args = None
        return True


def setup_logging(name: str, verbose: bool = False) -> Path:
    """콘솔 + logs/{name}_{시각}.log 로 동시에 기록하고 로그 파일 경로를 돌려준다."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"{name}_{now_kst():%Y%m%d_%H%M%S}.log"
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S KST")
    fmt.converter = lambda ts: datetime.fromtimestamp(ts, KST).timetuple()  # 로그 시각을 KST로
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    for handler in (logging.StreamHandler(), logging.FileHandler(log_path, encoding="utf-8")):
        handler.setFormatter(fmt)
        handler.addFilter(SecretMaskFilter())
        root.addHandler(handler)
    # requests/urllib3의 디버그 로그에는 전체 URL(키 포함)이 찍히므로 올리지 않는다
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    return log_path


@lru_cache(maxsize=None)
def load_config(name: str) -> dict:
    """config/{name}.yaml 을 읽는다."""
    with open(CONFIG_DIR / f"{name}.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def seoul_regions() -> list[dict]:
    """[{code, name}, ...] 서울 25개 구."""
    return list(load_config("regions")["seoul"])
