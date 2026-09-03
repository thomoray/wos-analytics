"""ADB-based tcpdump capture for WOS game traffic."""
import logging
import pathlib
import subprocess
import time

from capture.interface_detect import detect_game_interface
import config

logger = logging.getLogger(__name__)


class ADBCapture:
    """
    Manages a tcpdump capture session on a connected Android device via ADB.

    Workflow:
        capture = ADBCapture()
        capture.root()
        iface = capture.detect_interface()
        capture.start_capture(iface)
        # ... user navigates game ...
        capture.stop_capture()
        local_path = capture.pull_pcap("data/my-session.pcap")
    """

    def __init__(self, adb_path: str | None = None, adb_serial: str | None = None):
        get_setting = None
        try:
            from storage.settings import get as get_setting
        except Exception:
            get_setting = None

        if adb_path is None:
            adb_path = (get_setting("adb_path") if get_setting else None) or config.ADB_PATH
        if adb_serial is None and get_setting:
            adb_serial = get_setting("adb_serial") or None

        self.adb_path = adb_path
        self._configured_serial = adb_serial or None
        self._tcpdump_pid: str | None = None
        self._remote_pcap = config.REMOTE_PCAP_PATH
        self._serial: str | None = None

    # ------------------------------------------------------------------
    # Connection helpers
    # ------------------------------------------------------------------

    def check_adb_connection(self) -> bool:
        """Return True if at least one device is connected and authorised."""
        try:
            result = self._run(["devices"])
            lines = [l for l in result.splitlines() if l and not l.startswith("List")]
            return any("device" in l and "offline" not in l for l in lines)
        except Exception as exc:
            logger.warning("ADB connection check failed: %s", exc)
            return False

    def root(self) -> None:
        """Restart adbd as root and wait for the device to come back online."""
        logger.info("Gaining root access via adb root...")
        result = self._run(["root"])
        if "already running as root" in result or "restarting adbd as root" in result:
            # Wait for device to re-initialise after daemon restart
            time.sleep(2)
            self._run(["wait-for-device"])
            logger.info("Root access confirmed.")
        elif "cannot run as root" in result:
            logger.warning("Device does not support adb root — capture may fail.")

    def detect_interface(self) -> str:
        """Detect the active network interface on the device."""
        return detect_game_interface(self._base_args(), port=config.GAME_PORT)

    # ------------------------------------------------------------------
    # Capture lifecycle
    # ------------------------------------------------------------------

    def start_capture(self, interface: str, port: int = config.GAME_PORT) -> None:
        """Start tcpdump on the device in the background."""
        if self._tcpdump_pid:
            raise RuntimeError("A capture is already running (PID %s)" % self._tcpdump_pid)

        # Remove any stale pcap from a previous session
        self._shell(f"rm -f {self._remote_pcap}")

        cmd = (
            f"tcpdump -i {interface} -s 0 -U -w {self._remote_pcap} "
            f"tcp port {port} > /dev/null 2>&1 & echo $!"
        )
        pid = self._shell(cmd).strip()
        if not pid.isdigit():
            raise RuntimeError(f"Failed to start tcpdump — unexpected output: {pid!r}")

        self._tcpdump_pid = pid
        logger.info("tcpdump started on %s port %d (PID %s)", interface, port, pid)

    def stop_capture(self) -> None:
        """Send SIGTERM to the remote tcpdump process."""
        if not self._tcpdump_pid:
            logger.warning("stop_capture called but no capture is running")
            return
        logger.info("Stopping tcpdump (PID %s)...", self._tcpdump_pid)
        self._shell(f"kill {self._tcpdump_pid} 2>/dev/null || true")
        # Brief wait for tcpdump to flush and close the pcap
        time.sleep(1)
        self._tcpdump_pid = None

    def pull_pcap(self, local_path: str | pathlib.Path) -> pathlib.Path:
        """Pull the pcap file from the device to a local path."""
        local_path = pathlib.Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        logger.info("Pulling pcap to %s...", local_path)
        self._run(["pull", self._remote_pcap, str(local_path)])
        if not local_path.exists() or local_path.stat().st_size == 0:
            raise RuntimeError(f"Pulled pcap is missing or empty: {local_path}")
        logger.info("Pcap pulled: %s (%d bytes)", local_path, local_path.stat().st_size)
        # Clean up remote file
        self._shell(f"rm -f {self._remote_pcap}")
        return local_path

    def cancel(self) -> None:
        """Best-effort cleanup — stop tcpdump and remove remote file."""
        try:
            if self._tcpdump_pid:
                self._shell(f"kill {self._tcpdump_pid} 2>/dev/null || true")
                self._tcpdump_pid = None
        except Exception:
            pass
        try:
            self._shell(f"rm -f {self._remote_pcap}")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _adb(self, args: list[str], *, serial: str | None = None, timeout: int = 10) -> str:
        """One-shot adb invocation → stdout (empty on failure). Unlike `_run`,
        does not go through `_resolve_serial`, so it's safe during discovery."""
        prefix = [self.adb_path, "-s", serial] if serial else [self.adb_path]
        try:
            return subprocess.run(prefix + args, capture_output=True, text=True, timeout=timeout).stdout
        except Exception as exc:
            logger.warning("adb %s failed: %s", " ".join(args), exc)
            return ""

    def _list_attached(self) -> list[dict]:
        """[{serial, model}, ...] for attached, authorised devices."""
        out = []
        for line in self._adb(["devices", "-l"]).splitlines():
            if not line or line.startswith("List"):
                continue
            parts = line.split()
            if len(parts) < 2 or parts[1] != "device":
                continue
            model = next((p.split(":", 1)[1] for p in parts[2:] if p.startswith("model:")), "")
            out.append({"serial": parts[0], "model": model})
        return out

    def _android_id(self, serial: str) -> str:
        """Stable per-emulator-instance id — MuMu exposes one instance under
        several adb serials, and they all share this."""
        return self._adb(["shell", "settings", "get", "secure", "android_id"], serial=serial).strip()

    def _has_game_connection(self, serial: str) -> bool:
        """True if this device has a live TCP connection on the game port."""
        needle = f":{config.GAME_PORT}"
        return any(
            needle in l and ("ESTAB" in l or "SYN-SENT" in l)
            for l in self._adb(["shell", "ss", "-tn"], serial=serial).splitlines()
        )

    def _resolve_serial(self) -> str | None:
        """Pick a target device serial when multiple are attached to adb.

        MuMu exposes each emulator instance under several adb entries
        (`emulator-5554`, `127.0.0.1:16384`, …) and can run more than one
        instance at once. Priority:
          1. the serial chosen in Settings (adb_serial), if still attached
          2. the only attached device
          3. a device with a live game connection on GAME_PORT
          4. the first attached device (with a warning)
        The choice is pinned for the life of this capture session.
        """
        if self._serial:
            return self._serial

        attached = self._list_attached()
        serials = [d["serial"] for d in attached]
        if not serials:
            return None

        if self._configured_serial and self._configured_serial in serials:
            self._serial = self._configured_serial
            return self._serial

        if len(serials) == 1:
            self._serial = serials[0]
            return self._serial

        for s in serials:
            if self._has_game_connection(s):
                self._serial = s
                logger.info(
                    "Multiple ADB devices (%s); using %s (live game connection on port %d).",
                    ", ".join(serials), s, config.GAME_PORT,
                )
                return self._serial

        self._serial = serials[0]
        logger.warning(
            "Multiple ADB devices (%s), none with a game connection; using %s. "
            "Pick one under Settings → ADB.",
            ", ".join(serials), self._serial,
        )
        return self._serial

    @classmethod
    def list_devices(cls, adb_path: str | None = None) -> list[dict]:
        """[{serial, model, game_connected}, ...] for the Settings device picker,
        one row per real emulator instance (adb aliases collapsed by android_id)."""
        cap = cls(adb_path=adb_path)
        attached = cap._list_attached()

        # One device (possibly one instance under one serial) — no dedup or
        # game-connection probe needed; the picker has nothing to disambiguate.
        if len(attached) <= 1:
            return [{**d, "game_connected": False} for d in attached]

        by_instance: dict[str, dict] = {}
        for d in attached:
            serial = d["serial"]
            key = cap._android_id(serial) or serial
            existing = by_instance.get(key)
            prefer = serial.startswith("127.0.0.1:")   # a stable representative alias
            if existing is None or (prefer and not existing["serial"].startswith("127.0.0.1:")):
                by_instance[key] = {**d, "game_connected": cap._has_game_connection(serial)}
        devices = list(by_instance.values())
        devices.sort(key=lambda d: (not d["game_connected"], d["serial"]))
        return devices

    def _base_args(self) -> list[str]:
        """adb invocation prefix, pinned to a single device serial when known."""
        serial = self._resolve_serial()
        if serial:
            return [self.adb_path, "-s", serial]
        return [self.adb_path]

    def _run(self, args: list[str], timeout: int = 30) -> str:
        """Run an adb command and return stdout."""
        result = subprocess.run(
            self._base_args() + args,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return result.stdout + result.stderr

    def _shell(self, command: str, timeout: int = 30) -> str:
        """Run a shell command on the device and return stdout."""
        result = subprocess.run(
            self._base_args() + ["shell", command],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return result.stdout.strip()
