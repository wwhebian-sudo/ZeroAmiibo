"""Optional local Amiibo UID re-signing helper using user-supplied key_retail.bin.

Implements only the standard NTAG215/Amiibo UID rotation interface.
NO Nintendo cryptographic keys are embedded, bundled, or hardcoded here.
If `key_retail.bin` is missing or `pyamiibo` / `cryptography` is not installed,
falls back cleanly to unsigned UID+BCC rotation.
"""
from __future__ import annotations

from pathlib import Path

from app.amiibo import rotate_uid_in_dump


def resign_with_new_uid(data: bytes, key_path: Path | None) -> tuple[bytes, str, bool]:
    """Rotate UID to a random 7-byte value.

    Returns `(new_data, uid_hex, resigned_with_keys)`.
    """
    if key_path and key_path.exists():
        try:
            # Optional user-installed pyamiibo library for full HMAC/AES re-signing
            from amiibo import AmiiboDump, AmiiboMasterKey  # type: ignore

            with key_path.open("rb") as kf:
                master_keys = AmiiboMasterKey.from_combined_bin(kf.read())
            dump = AmiiboDump(master_keys, data)
            dump.unlock()
            import os
            new_uid = bytes([0x04]) + os.urandom(6)
            dump.uid_hex = new_uid.hex()
            dump.lock()
            return bytes(dump.data), new_uid.hex(), True
        except Exception:
            pass

    new_data, new_uid = rotate_uid_in_dump(data)
    return new_data, new_uid, False
