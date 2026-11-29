#!/usr/bin/python3
"""Resolve the remote IPv4 address and reserve the client's FakeTCP source port."""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path


def main() -> None:
    binary, config_path, host, server_port, local_port = sys.argv[1:]
    try:
        remote = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_DGRAM)[0][4][0]
        # udp2raw does not bind its TCP source port when --source-port is set.
        # Keep the port reserved across exec so the nftables match is exclusive.
        reservation = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        reservation.bind(("0.0.0.0", int(local_port)))
        reservation.set_inheritable(True)

        # Keep the expanded config out of process arguments and off disk.
        fd = os.memfd_create("udp2raw-config", flags=0)
        with os.fdopen(fd, "w", closefd=False, encoding="utf-8") as config:
            config.write(Path(config_path).read_text(encoding="utf-8"))
            config.write(f"-r {remote}:{server_port}\n")
        os.lseek(fd, 0, os.SEEK_SET)
        os.execv(binary, [binary, "--log-level", "3", "--conf-file", f"/proc/self/fd/{fd}"])
    except OSError as exc:
        # Keep configuration contents out of systemd's journal.
        sys.exit(f"udp2raw client setup failed: {exc.strerror or type(exc).__name__}")


if __name__ == "__main__":
    main()
