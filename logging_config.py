# logging_config.py
"""cad.* logger'ları için merkezi log yapılandırması.

Ortam değişkenleri
------------------
CAD_LOG_LEVEL          Root ("cad") logger seviyesi            (varsayılan: DEBUG)
CAD_LOG_CONSOLE_LEVEL  Konsol handler seviyesi                 (varsayılan: WARNING)
CAD_LOG_FILE_LEVEL     Dosya handler seviyesi                  (varsayılan: DEBUG)
CAD_LOG_TO_CONSOLE     0/false/no/off ile konsolu kapatır      (varsayılan: 1)
CAD_LOG_DIR            Log klasörü                             (varsayılan: logs)
CAD_LOG_TRUNCATE       Her süreçte aktif dosyayı sıfırla       (varsayılan: 1)
CAD_LOG_DEDUP_WINDOW  Tekrar bastırma penceresi (sn); 0 = kapalı (varsayılan: 1.0)
CAD_LOG_COLOR          1/0 ile renkli çıktıyı zorla            (varsayılan: otomatik)
CAD_LOG_MODULES        Modül bazlı seviye: "cad.a=DEBUG,cad.b=WARNING"
"""
from __future__ import annotations

import logging
import os
import sys
from collections import OrderedDict
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import RLock
from time import monotonic

__all__ = ["CadLogger", "DuplicateMessageFilter"]

_LEVELS: dict[str, int] = {
    "NOTSET": logging.NOTSET,
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARN": logging.WARNING,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
    "FATAL": logging.CRITICAL,
}
_FALSY = {"0", "false", "no", "off"}
_SESSION_ENV = "CAD_LOG_SESSION"  # çocuk süreçlere miras kalır


def parse_level(value: str | None, default: int) -> int:
    """'DEBUG', 'warning' ya da '10' gibi değerleri sayıya çevirir."""
    if value is None:
        return default
    text = str(value).strip().upper()
    if not text:
        return default
    if text.isdigit():
        return int(text)
    return _LEVELS.get(text, default)


# ============================================================================
# FILTERS
# ============================================================================

class DuplicateMessageFilter(logging.Filter):
    """Aynı (logger, seviye, mesaj) üçlüsünü `window_seconds` içinde bastırır.

    Pencere SABİTTİR: bastırılan tekrarlar pencereyi uzatmaz, bu yüzden
    sürekli tekrar eden bir mesaj en az her `window_seconds` bir görünür.
    Traceback / stack_info içeren kayıtlar asla bastırılmaz.
    """

    def __init__(self, window_seconds: float = 1.0, max_tracked: int = 2048) -> None:
        super().__init__()
        self._window = max(0.0, float(window_seconds))
        self._max_tracked = max(1, int(max_tracked))
        # Eklenme sırası = zaman sırası (tekrarlar güncellenmediği için).
        self._recent: OrderedDict[tuple[str, int, str], float] = OrderedDict()
        self._lock = RLock()

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info or record.stack_info:
            return True

        # Argümansız düz string mesajlarda formatlama maliyetinden kaçın.
        if isinstance(record.msg, str) and not record.args:
            message = record.msg
        else:
            try:
                message = record.getMessage()
            except Exception:
                return True  # Bozuk format: yine de kaydı kaybetme.

        if not message.strip():
            return False
        if self._window <= 0:
            return True

        now = monotonic()
        key = (record.name, record.levelno, message)

        with self._lock:
            recent = self._recent
            # Süresi dolanları baştan temizle.
            while recent:
                oldest_key = next(iter(recent))
                if now - recent[oldest_key] < self._window:
                    break
                del recent[oldest_key]

            if key in recent:
                return False

            recent[key] = now
            while len(recent) > self._max_tracked:
                recent.popitem(last=False)

        return True


# ============================================================================
# FORMATTERS
# ============================================================================

def _supports_color(stream) -> bool:
    forced = os.environ.get("CAD_LOG_COLOR", "").strip().lower()
    if forced:
        return forced not in _FALSY
    if "NO_COLOR" in os.environ:
        return False
    isatty = getattr(stream, "isatty", None)
    if not callable(isatty) or not isatty():
        return False
    if os.name == "nt":
        os.system("")  # Windows 10+ konsolunda ANSI/VT desteğini açar.
    return True


class _ColorFormatter(logging.Formatter):
    """`%(levelname_colored)s` alanını sağlar; renk kapalıysa düz metin verir."""

    COLORS = {
        "DEBUG": "\033[36m",
        "INFO": "\033[32m",
        "WARNING": "\033[33m",
        "ERROR": "\033[31m",
        "CRITICAL": "\033[41m",
    }
    RESET = "\033[0m"

    def __init__(self, fmt: str, datefmt: str | None = None, use_color: bool = True) -> None:
        super().__init__(fmt=fmt, datefmt=datefmt)
        self._use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        text = f"{record.levelname:<8}"
        if self._use_color:
            color = self.COLORS.get(record.levelname, "")
            if color:
                text = f"{color}{text}{self.RESET}"
        record.levelname_colored = text
        return super().format(record)


# ============================================================================
# LOGGER
# ============================================================================

class CadLogger:
    """Tüm cad.* logger'larının merkezi yapılandırma noktası."""

    ROOT_NAME = "cad"

    MODULE_LEVELS: dict[str, str] = {}

    _configured_names: set[str] = set()
    _root_configured = False
    _config_lock = RLock()

    # ---- ortam / seviye yardımcıları --------------------------------------

    @staticmethod
    def _env(key: str, default: str = "") -> str:
        return os.environ.get(key, default).strip()

    @classmethod
    def _env_flag(cls, key: str, default: bool) -> bool:
        raw = cls._env(key, "1" if default else "0").lower()
        return raw not in _FALSY

    @classmethod
    def _console_level(cls) -> int:
        return parse_level(cls._env("CAD_LOG_CONSOLE_LEVEL", "WARNING"), logging.WARNING)

    @classmethod
    def _file_level(cls) -> int:
        return parse_level(cls._env("CAD_LOG_FILE_LEVEL", "DEBUG"), logging.DEBUG)

    @classmethod
    def _root_level(cls) -> int:
        return parse_level(cls._env("CAD_LOG_LEVEL", "DEBUG"), logging.DEBUG)

    @classmethod
    def _dedup_window(cls) -> float:
        try:
            return float(cls._env("CAD_LOG_DEDUP_WINDOW", "1.0"))
        except ValueError:
            return 1.0

    @classmethod
    def _console_enabled(cls) -> bool:
        return cls._env_flag("CAD_LOG_TO_CONSOLE", True)

    @classmethod
    def _module_levels(cls) -> dict[str, int]:
        """MODULE_LEVELS + CAD_LOG_MODULES (ortam değişkeni önceliklidir)."""
        levels: dict[str, int] = {}
        for name, lvl in cls.MODULE_LEVELS.items():
            parsed = parse_level(lvl, -1)
            if parsed >= 0:
                levels[cls._full_name(name)] = parsed

        for item in cls._env("CAD_LOG_MODULES").split(","):
            name, sep, lvl = item.partition("=")
            parsed = parse_level(lvl, -1)
            if sep and name.strip() and parsed >= 0:
                levels[cls._full_name(name.strip())] = parsed
        return levels

    @classmethod
    def _full_name(cls, name: str) -> str:
        if name == cls.ROOT_NAME or name.startswith(cls.ROOT_NAME + "."):
            return name
        return f"{cls.ROOT_NAME}.{name}"

    # ---- handler üreticiler ----------------------------------------------

    @classmethod
    def _build_console_handler(cls) -> logging.Handler:
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(cls._console_level())
        handler.setFormatter(_ColorFormatter(
            fmt="%(asctime)s [%(levelname_colored)s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
            use_color=_supports_color(sys.stdout),
        ))
        handler.addFilter(DuplicateMessageFilter(cls._dedup_window()))
        return handler

    @classmethod
    def _build_file_handler(cls) -> logging.Handler:
        log_dir = Path(cls._env("CAD_LOG_DIR", "logs"))
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "cad.log"

        # Aktif dosya YALNIZCA oturumu başlatan (ana) süreçte sıfırlanır.
        # Çocuk süreçler (multiprocessing/subprocess) ortam değişkeni sayesinde
        # sıfırlama yapmaz; aksi halde ana sürecin logları silinirdi.
        if cls._env_flag("CAD_LOG_TRUNCATE", True) and not os.environ.get(_SESSION_ENV):
            try:
                with open(log_path, "w", encoding="utf-8"):
                    pass
            except OSError:
                pass
        os.environ[_SESSION_ENV] = str(os.getpid())

        handler = RotatingFileHandler(
            log_path,
            maxBytes=4_000_000,
            backupCount=5,
            encoding="utf-8",
            delay=True,  # Dosya ilk kayıtta açılır.
        )
        handler.setLevel(cls._file_level())
        handler.setFormatter(logging.Formatter(
            fmt="%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        handler.addFilter(DuplicateMessageFilter(cls._dedup_window()))
        return handler

    # ---- yapılandırma -----------------------------------------------------

    @classmethod
    def _configure_root_once(cls) -> None:
        if cls._root_configured:
            return

        with cls._config_lock:
            if cls._root_configured:
                return

            root = logging.getLogger(cls.ROOT_NAME)
            root.setLevel(cls._root_level())
            root.propagate = False

            for handler in root.handlers[:]:
                root.removeHandler(handler)
                try:
                    handler.close()
                except Exception:
                    pass

            if cls._console_enabled():
                root.addHandler(cls._build_console_handler())

            try:
                root.addHandler(cls._build_file_handler())
            except Exception as exc:
                print(f"[CadLogger] Dosya handler kurulamadı: {exc}", file=sys.stderr)

            cls._root_configured = True

    @classmethod
    def get(cls, name: str = ROOT_NAME) -> logging.Logger:
        cls._configure_root_once()
        full_name = cls._full_name(name)
        log = logging.getLogger(full_name)

        with cls._config_lock:
            if full_name in cls._configured_names:
                return log

            # Root logger'a dokunma: seviyesi _configure_root_once / setup() ile belirlenir.
            if full_name != cls.ROOT_NAME:
                level = cls._module_levels().get(full_name)
                if level is not None:
                    log.setLevel(level)  # Yoksa NOTSET kalır ve üstten miras alır.

            cls._configured_names.add(full_name)
        return log

    @classmethod
    def set_module_level(cls, name: str, level: str) -> None:
        numeric = parse_level(level, -1)
        if numeric < 0:
            raise ValueError(f"Geçersiz log seviyesi: {level}")

        full_name = cls._full_name(name)
        with cls._config_lock:
            logging.getLogger(full_name).setLevel(numeric)
            cls._configured_names.add(full_name)  # get() bu seviyeyi ezmesin.

    @classmethod
    def setup(cls, level: str = "INFO") -> None:
        """Root seviyesini açıkça ayarlar (ortam değişkenini ezer)."""
        numeric = parse_level(level, -1)
        if numeric < 0:
            raise ValueError(f"Geçersiz root log seviyesi: {level}")

        cls._configure_root_once()
        logging.getLogger(cls.ROOT_NAME).setLevel(numeric)

    @classmethod
    def reset(cls) -> None:
        """Yapılandırmayı sıfırlar (test / yeniden yapılandırma için)."""
        with cls._config_lock:
            root = logging.getLogger(cls.ROOT_NAME)
            for handler in root.handlers[:]:
                root.removeHandler(handler)
                try:
                    handler.close()
                except Exception:
                    pass
            for name in cls._configured_names:
                logging.getLogger(name).setLevel(logging.NOTSET)
            cls._configured_names.clear()
            cls._root_configured = False

    @classmethod
    def log_file_path(cls) -> Path | None:
        for handler in logging.getLogger(cls.ROOT_NAME).handlers:
            if isinstance(handler, RotatingFileHandler):
                return Path(handler.baseFilename)
        return None

    @classmethod
    def print_summary(cls) -> None:
        """Aktif yapılandırmayı konsola bas."""
        cls._configure_root_once()

        root = logging.getLogger(cls.ROOT_NAME)
        log_path = cls.log_file_path()
        name = logging.getLevelName

        print("=" * 64)
        print(" LOG YAPILANDIRMASI")
        print("=" * 64)
        print(f"  Root seviye   : {name(root.level)}")
        print(
            f"  Konsol seviye : {name(cls._console_level())}"
            + ("" if cls._console_enabled() else "  (kapalı)")
        )
        print(f"  Dosya seviye  : {name(cls._file_level())}")
        print(f"  Dosya         : {log_path if log_path else '<yok>'}")
        print("-" * 64)
        for module, level in sorted(cls._module_levels().items()):
            print(f"  {module:<40} {name(level)}")
        print("=" * 64)