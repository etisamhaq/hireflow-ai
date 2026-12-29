"""Payload codec: encrypts every payload before it leaves our process.

CVs, emails and salaries are personal data. With this codec the Temporal server (and anyone who
can read its database) only sees ciphertext. Workers, the API and the codec endpoint used by the
Temporal UI share the key in HIREFLOW_ENCRYPTION_KEY.
"""

import base64
import dataclasses
import os
from collections.abc import Sequence

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from temporalio.api.common.v1 import Payload
from temporalio.converter import DataConverter, PayloadCodec

ENCODING = b"binary/encrypted"
KEY_ID = b"hireflow-key-1"


class EncryptionCodec(PayloadCodec):
    def __init__(self, key: str) -> None:
        raw = base64.urlsafe_b64decode(key)
        if len(raw) != 32:
            raise ValueError("HIREFLOW_ENCRYPTION_KEY must be 32 bytes, base64url encoded")
        self._aes = AESGCM(raw)

    async def encode(self, payloads: Sequence[Payload]) -> list[Payload]:
        return [
            Payload(
                metadata={"encoding": ENCODING, "encryption-key-id": KEY_ID},
                data=self._encrypt(p.SerializeToString()),
            )
            for p in payloads
        ]

    async def decode(self, payloads: Sequence[Payload]) -> list[Payload]:
        out: list[Payload] = []
        for p in payloads:
            if p.metadata.get("encoding") != ENCODING:
                out.append(p)  # not ours (e.g. written before encryption was turned on)
                continue
            if p.metadata.get("encryption-key-id") != KEY_ID:
                raise ValueError("Unknown encryption key id")
            out.append(Payload.FromString(self._decrypt(p.data)))
        return out

    def _encrypt(self, data: bytes) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._aes.encrypt(nonce, data, None)

    def _decrypt(self, data: bytes) -> bytes:
        return self._aes.decrypt(data[:12], data[12:], None)


def data_converter(key: str) -> DataConverter:
    if not key:
        return DataConverter.default
    return dataclasses.replace(DataConverter.default, payload_codec=EncryptionCodec(key))
