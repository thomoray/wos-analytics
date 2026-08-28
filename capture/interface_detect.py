"""Detect the correct Android network interface to capture game traffic on."""
import logging
import subprocess

logger = logging.getLogger(__name__)

# Interfaces to try in order of preference if auto-detection fails
FALLBACK_INTERFACES = ["wlan0", "eth0", "rmnet0", "rmnet_data0"]


def detect_game_interface(adb_args: list[str] | str, port: int = 30101) -> str:
    """
    Detect which network interface has an active connection to the game server.

    Strategy:
    1. Check `ss -tnp` / `netstat -tn` for an established connection on the game port
       and map it to an interface via the source IP.
    2. Fall back to scanning `ip route get 1.1.1.1` to find the default interface.
    3. Fall back to the first interface in FALLBACK_INTERFACES that exists on the device.
    """
    if isinstance(adb_args, str):
        adb_args = [adb_args]

    # Try ip route first — fastest and most reliable on MuMu
    try:
        result = _adb_shell(adb_args, "ip route get 1.1.1.1")
        for part in result.split():
            if part == "dev":
                idx = result.split().index("dev")
                iface = result.split()[idx + 1]
                logger.info("Detected interface via ip route: %s", iface)
                return iface
    except Exception:
        pass

    # Try ss to find an established connection on the game port
    try:
        result = _adb_shell(adb_args, f"ss -tnp sport = :{port} or dport = :{port}")
        for line in result.splitlines():
            if "ESTAB" in line:
                # Extract local address, then resolve to interface
                parts = line.split()
                if len(parts) >= 4:
                    local_addr = parts[3]
                    local_ip = local_addr.rsplit(":", 1)[0].strip("[]")
                    iface = _ip_to_interface(adb_args, local_ip)
                    if iface:
                        logger.info("Detected interface via ss: %s", iface)
                        return iface
    except Exception:
        pass

    # Fall back to checking which interfaces exist
    available = list_interfaces(adb_args)
    for candidate in FALLBACK_INTERFACES:
        if candidate in available:
            logger.info("Using fallback interface: %s", candidate)
            return candidate

    if available:
        logger.info("Using first available interface: %s", available[0])
        return available[0]

    raise RuntimeError("Could not detect a suitable network interface on the device")


def list_interfaces(adb_args: list[str]) -> list[str]:
    """Return all network interface names visible on the device."""
    try:
        result = _adb_shell(adb_args, "ip link show")
        interfaces = []
        for line in result.splitlines():
            if ": " in line and line[0].isdigit():
                name = line.split(": ")[1].split("@")[0].strip()
                if name != "lo":
                    interfaces.append(name)
        return interfaces
    except Exception:
        return []


def _ip_to_interface(adb_args: list[str], ip: str) -> str | None:
    """Map a local IP address to its interface name."""
    try:
        result = _adb_shell(adb_args, "ip addr show")
        current_iface = None
        for line in result.splitlines():
            line = line.strip()
            if line and line[0].isdigit() and ": " in line:
                current_iface = line.split(": ")[1].split("@")[0].strip()
            elif line.startswith("inet ") and ip in line and current_iface:
                return current_iface
    except Exception:
        pass
    return None


def _adb_shell(adb_args: list[str], command: str) -> str:
    result = subprocess.run(
        adb_args + ["shell", command],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode != 0:
        raise RuntimeError(f"adb shell failed: {result.stderr.strip()}")
    return result.stdout.strip()
