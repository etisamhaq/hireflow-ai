"""Connect to Temporal with the encryption codec, as every part of HireFlow must."""

from temporalio.client import Client

from hireflow.codec import data_converter
from hireflow.config import get_settings


async def connect(namespace: str | None = None) -> Client:
    s = get_settings()
    return await Client.connect(
        s.temporal_address,
        namespace=namespace or s.namespace,
        data_converter=data_converter(s.encryption_key),
    )
