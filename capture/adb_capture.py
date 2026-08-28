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

    def __init__(self, adb_path: str | None = None):
        if adb_path is None:
            try:
                from storage.settings import get as get_setting
                adb_path = get_setting("adb_path") or config.ADB_PATH
            except Exception:
                adb_path = config.ADB_PATH
        self.adb_path = adb_path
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

    def _resolve_serial(self) -> str | None:
        """Pick a target device serial, in case multiple are attached to adb.

        MuMu can expose the same emulator instance under two adb entries
        (e.g. `emulator-5554` and `127.0.0.1:<port>`), which makes bare
        `adb shell ...` calls fail with "more than one device/emulator".
        Pin a single serial for the life of this capture session instead.
        """
        if self._serial:
            return self._serial
        try:
            result = subprocess.run(
                [self.adb_path, "devices"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            lines = [l for l in result.stdout.splitlines() if l and not l.startswith("List")]
            candidates = [
                parts[0] for l in lines if len(parts := l.split()) >= 2 and parts[1] == "device"
            ]
            if candidates:
                self._serial = candidates[0]
                if len(candidates) > 1:
                    logger.warning(
                        "Multiple ADB devices attached (%s); using %s.",
                        ", ".join(candidates), self._serial,
                    )
        except Exception as exc:
            logger.warning("Failed to resolve ADB device serial: %s", exc)
        return self._serial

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
