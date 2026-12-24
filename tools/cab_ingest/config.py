"""Configuration loader for TechBIT cab_ingest server.

Reads settings from environment variables and an optional devices.json key file.
Never hardcodes production credentials; local development defaults are strictly
opt-in or scoped to localhost testing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hmac
import json
import os
from pathlib import Path
import secrets
from typing import Dict, Optional, Tuple


# Default local-only demo device keys used ONLY when no devices.json is present
# and allow_demo_keys=True (matches tools/cab_ingest/demo_feed.py).
# No Ukrainian operator has the code 00, so nobody can be called on the demo phones.
DEMO_DEVICE_KEYS: Dict[str, Dict[str, str]] = {
    "CAB_A1B2C3": {"key": "demo-dev-key-cab-01", "fleet": "Львів-Транс (Демо)", "label": "DAF XF 105", "phone": "+380000000001"},
    "CAB_D4E5F6": {"key": "demo-dev-key-cab-02", "fleet": "Львів-Транс (Демо)", "label": "MAN TGX 18.480", "phone": "+380000000002"},
    "CAB_789ABC": {"key": "demo-dev-key-cab-03", "fleet": "Львів-Транс (Демо)", "label": "Volvo FH 500", "phone": "+380000000003"},
    "CAB_DEF012": {"key": "demo-dev-key-cab-04", "fleet": "Львів-Транс (Демо)", "label": "Scania R450"},
}

# Keys from devices.json.example. They are public, like the demo keys above.
EXAMPLE_DEVICE_KEYS: Tuple[str, ...] = (
    "replace-with-32-byte-random-hex-from-nvs",
    "replace-with-another-unique-device-key",
)
PUBLIC_DEVICE_KEYS: Tuple[str, ...] = EXAMPLE_DEVICE_KEYS + tuple(d["key"] for d in DEMO_DEVICE_KEYS.values())
MIN_DEVICE_KEY_LEN = 16


class ConfigError(ValueError):
    """Settings the server must not start with. The text is shown to the operator."""


@dataclass(frozen=True)
class DeviceRecord:
    dev_id: str
    key: str
    fleet: str = "Default Fleet"
    label: str = ""
    phone: str = ""  # Only the demo trucks set it here, real phones are entered in the console


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8787
    data_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent / "data")
    devices_file: Optional[Path] = None
    allow_demo_keys: bool = True
    cfg_version: int = 1
    offline_after_sec: int = 1800  # 30 min without packets -> offline
    location_days: int = 365  # Older places are erased, 0 keeps them for ever
    max_body_bytes: int = 65536
    max_ota_bytes: int = 4 * 1024 * 1024  # 4 MiB max ESP32-S3 OTA image
    fault_mode: str = "normal"  # normal | http_500 | silent | drop_ack
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_poll_callbacks: bool = False
    public_base_url: str = ""
    trust_proxy: bool = False
    admin_token: str = ""
    dispatcher_user: str = "dispatcher"
    dispatcher_password: str = ""
    session_secret: str = field(default_factory=lambda: secrets.token_hex(32))
    session_ttl_sec: int = 43200
    devices: Dict[str, DeviceRecord] = field(default_factory=dict)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "fleet.db"

    @property
    def jsonl_path(self) -> Path:
        return self.data_dir / "ingest.jsonl"

    @property
    def ota_dir(self) -> Path:
        return self.data_dir / "ota"

    @property
    def auth_enabled(self) -> bool:
        return bool(self.dispatcher_password)

    @property
    def cookie_secure(self) -> bool:
        return self.public_base_url.lower().startswith("https://")

    @property
    def rejected_device_keys(self) -> Tuple[str, ...]:
        """Public keys that must not work here, even if the database already has them."""
        return EXAMPLE_DEVICE_KEYS if self.allow_demo_keys else PUBLIC_DEVICE_KEYS

    def verify_device_key(self, dev_id: str, provided_key: str) -> Optional[DeviceRecord]:
        """Constant-time verification of X-Device-Key for static configured devices."""
        if not dev_id or not provided_key:
            return None
        rec = self.devices.get(dev_id)
        if rec is None:
            return None
        if hmac.compare_digest(rec.key.encode("utf-8"), provided_key.encode("utf-8")):
            return rec
        return None


def load_devices_file(path: Path) -> Dict[str, DeviceRecord]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    out: Dict[str, DeviceRecord] = {}
    items = raw.get("devices", raw) if isinstance(raw, dict) else {}
    if not isinstance(items, dict):
        raise ValueError("devices.json must be a JSON object mapping dev_id -> key/config")
    for dev_id, val in items.items():
        if isinstance(val, str):
            out[dev_id] = DeviceRecord(dev_id=dev_id, key=val)
        elif isinstance(val, dict) and isinstance(val.get("key"), str):
            out[dev_id] = DeviceRecord(
                dev_id=dev_id,
                key=val["key"],
                fleet=str(val.get("fleet", "Default Fleet")),
                label=str(val.get("label", "")),
            )
    weak = [
        rec.dev_id
        for rec in out.values()
        if len(rec.key.strip()) < MIN_DEVICE_KEY_LEN or rec.key.strip().lower().startswith("replace-with")
    ]
    if weak:
        raise ConfigError(
            f"{path}: placeholder or too short device key for {', '.join(weak)}. "
            f"Give every board its own random key of at least {MIN_DEVICE_KEY_LEN} characters "
            '(python3 -c "import secrets; print(secrets.token_hex(16))"), '
            "or remove the board from the file. A board that is already registered keeps its old key: "
            "after the start, rotate its key in the console and write the rotated key to the cab"
        )
    return out


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _location_days() -> int:
    raw = os.environ.get("TECHBIT_LOCATION_DAYS", "").strip() or "365"
    if not raw.isascii() or not raw.isdigit() or int(raw) > 36500:
        raise ConfigError(f"TECHBIT_LOCATION_DAYS must be a whole number of days from 0 to 36500, not {raw!r}")
    return int(raw)


def load_config(
    *,
    host: Optional[str] = None,
    port: Optional[int] = None,
    data_dir: Optional[Path] = None,
    devices_file: Optional[Path] = None,
    allow_demo_keys: Optional[bool] = None,
    fault_mode: Optional[str] = None,
    dispatcher_user: Optional[str] = None,
    dispatcher_password: Optional[str] = None,
) -> ServerConfig:
    base_dir = Path(__file__).resolve().parent
    resolved_data = data_dir or Path(os.environ.get("TECHBIT_DATA_DIR", str(base_dir / "data")))
    env_dev_file = os.environ.get("TECHBIT_DEVICES_FILE", "").strip()
    resolved_dev_file: Optional[Path] = devices_file
    if resolved_dev_file is None and env_dev_file:
        resolved_dev_file = Path(env_dev_file)
    elif resolved_dev_file is None and (base_dir / "devices.json").exists():
        resolved_dev_file = base_dir / "devices.json"

    resolved_host = host or os.environ.get("TECHBIT_HOST", "127.0.0.1")
    disp_pass = (
        dispatcher_password
        if dispatcher_password is not None
        else os.environ.get("TECHBIT_DISPATCHER_PASS", "").strip()
    )
    is_local_host = resolved_host in ("127.0.0.1", "localhost", "::1")
    if not is_local_host and not disp_pass:
        raise ConfigError(
            f"no dispatcher password, but the server would listen on {resolved_host or 'all interfaces'}. "
            "Without a password anyone who can reach it controls the console. "
            "Set TECHBIT_DISPATCHER_PASS, or use --host 127.0.0.1 for an open local demo"
        )
    default_demo = is_local_host and not bool(disp_pass)

    demo_allowed = (
        allow_demo_keys
        if allow_demo_keys is not None
        else _env_bool("TECHBIT_ALLOW_DEMO_KEYS", default_demo)
    )

    devices: Dict[str, DeviceRecord] = {}
    if resolved_dev_file is not None and resolved_dev_file.is_file():
        devices.update(load_devices_file(resolved_dev_file))
    if demo_allowed and not devices:
        for dev_id, info in DEMO_DEVICE_KEYS.items():
            devices[dev_id] = DeviceRecord(
                dev_id=dev_id,
                key=info["key"],
                fleet=info["fleet"],
                label=info["label"],
                phone=info.get("phone", ""),
            )

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    disp_user = (
        dispatcher_user
        if dispatcher_user is not None
        else os.environ.get("TECHBIT_DISPATCHER_USER", "dispatcher").strip() or "dispatcher"
    )
    sess_secret = os.environ.get("TECHBIT_SESSION_SECRET", "").strip() or secrets.token_hex(32)

    return ServerConfig(
        host=resolved_host,
        port=int(port if port is not None else os.environ.get("TECHBIT_PORT", "8787")),
        data_dir=resolved_data,
        devices_file=resolved_dev_file,
        allow_demo_keys=demo_allowed,
        cfg_version=int(os.environ.get("TECHBIT_CFG_VERSION", "1")),
        offline_after_sec=int(os.environ.get("TECHBIT_OFFLINE_SEC", "1800")),
        location_days=_location_days(),
        fault_mode=(fault_mode or os.environ.get("TECHBIT_FAULT_MODE", "normal")).strip().lower(),
        telegram_bot_token=token,
        telegram_chat_id=chat_id,
        telegram_poll_callbacks=_env_bool("TELEGRAM_POLL_CALLBACKS", bool(token and chat_id)),
        public_base_url=os.environ.get("TECHBIT_PUBLIC_URL", "").strip().rstrip("/"),
        trust_proxy=_env_bool("TECHBIT_TRUST_PROXY", False),
        admin_token=os.environ.get("TECHBIT_ADMIN_TOKEN", "").strip(),
        dispatcher_user=disp_user,
        dispatcher_password=disp_pass,
        session_secret=sess_secret,
        session_ttl_sec=int(os.environ.get("TECHBIT_SESSION_TTL_SEC", "43200")),
        devices=devices,
    )
