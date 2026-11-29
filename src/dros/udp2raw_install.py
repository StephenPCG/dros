from __future__ import annotations

import hashlib
import platform

from dros.executor import SystemExecutor
from dros.wgsd_install import _download_url, _extract_archive_member

UDP2RAW_BINARY = "/usr/local/bin/udp2raw"
_VERSION = "20230206.0"
_ARCHIVE_URL = (
    f"https://github.com/wangyu-/udp2raw/releases/download/{_VERSION}/udp2raw_binaries.tar.gz"
)
_ARCHIVE_SHA256 = "503cf5781aa97e50b4954c6bc4622c3ea6be02f6a35def4bb3b3eaf95bd2c7e8"
_ARCHIVE_MEMBERS = {
    "x86_64": "udp2raw_amd64",
    "i686": "udp2raw_x86",
    "armv7l": "udp2raw_arm",
}


def install_udp2raw(executor: SystemExecutor) -> None:
    if not executor.is_real_root or executor.exists(UDP2RAW_BINARY):
        return
    architecture = platform.machine()
    member = _ARCHIVE_MEMBERS.get(architecture)
    if member is None:
        if executor.verbose >= 1:
            executor.console.print(
                f"udp2raw has no bundled binary for {architecture}; "
                f"install it at {UDP2RAW_BINARY} if needed",
                markup=False,
            )
        return
    archive = _download_url(_ARCHIVE_URL, 60.0)
    if hashlib.sha256(archive).hexdigest() != _ARCHIVE_SHA256:
        raise ValueError("udp2raw release archive failed SHA-256 verification")
    payload = _extract_archive_member(archive, member)
    executor.write_binary_file(UDP2RAW_BINARY, payload, mode=0o755)
