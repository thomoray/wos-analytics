"""PCAP and PCAPNG parser using dpkt. Reassembles TCP streams."""
import logging
import pathlib
import struct
from typing import Iterator

import dpkt

from pcap.stream import StreamKey, TCPSegment, TCPStream

logger = logging.getLogger(__name__)

PCAP_MAGIC_LE = 0xA1B2C3D4
PCAP_MAGIC_BE = 0xD4C3B2A1
PCAPNG_MAGIC = 0x0A0D0D0A


class PcapReader:
    """
    Parses both classic PCAP and PCAPNG files.
    Yields TCPSegments for Ethernet/IPv4/TCP packets only.
    """

    def __init__(self, filepath: str | pathlib.Path):
        self.filepath = pathlib.Path(filepath)

    def _detect_format(self) -> str:
        with open(self.filepath, "rb") as f:
            magic = struct.unpack("<I", f.read(4))[0]
        if magic in (PCAP_MAGIC_LE, PCAP_MAGIC_BE):
            return "pcap"
        if magic == PCAPNG_MAGIC:
            return "pcapng"
        raise ValueError(f"Unknown file format (magic: 0x{magic:08X}): {self.filepath}")

    def iter_tcp_segments(self) -> Iterator[TCPSegment]:
        """Yield all IPv4 TCP segments from the capture file."""
        fmt = self._detect_format()
        try:
            with open(self.filepath, "rb") as f:
                if fmt == "pcapng":
                    reader = dpkt.pcapng.Reader(f)
                else:
                    reader = dpkt.pcap.Reader(f)

                for timestamp, raw in reader:
                    seg = self._parse_packet(timestamp, raw)
                    if seg is not None:
                        yield seg
        except Exception as exc:
            logger.error("Error reading pcap %s: %s", self.filepath, exc)

    def reassemble_streams(self) -> dict[StreamKey, TCPStream]:
        """
        Collect all TCP segments and reassemble into per-direction streams.
        Returns a dict keyed by (src_ip, src_port, dst_ip, dst_port).
        """
        streams: dict[StreamKey, TCPStream] = {}
        for seg in self.iter_tcp_segments():
            key: StreamKey = (seg.src_ip, seg.src_port, seg.dst_ip, seg.dst_port)
            if key not in streams:
                streams[key] = TCPStream(key)
            streams[key].add_segment(seg)
        logger.info("Reassembled %d TCP streams from %s", len(streams), self.filepath.name)
        return streams

    def _parse_packet(self, timestamp: float, raw: bytes) -> TCPSegment | None:
        """Parse a raw Ethernet frame into a TCPSegment, or None if not applicable."""
        try:
            eth = dpkt.ethernet.Ethernet(raw)
            if not isinstance(eth.data, dpkt.ip.IP):
                return None
            ip = eth.data
            if not isinstance(ip.data, dpkt.tcp.TCP):
                return None
            tcp = ip.data
            if not tcp.data:
                return None

            src_ip = _ip_to_str(ip.src)
            dst_ip = _ip_to_str(ip.dst)

            return TCPSegment(
                src_ip=src_ip,
                dst_ip=dst_ip,
                src_port=tcp.sport,
                dst_port=tcp.dport,
                seq=tcp.seq,
                data=bytes(tcp.data),
                timestamp=timestamp,
            )
        except Exception:
            return None


def _ip_to_str(raw: bytes) -> str:
    return ".".join(str(b) for b in raw)
