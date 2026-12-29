# Encryption: payload codec and codec server

Workflow inputs, results, Signals and Updates are stored in Temporal's database. HireFlow's include CVs, emails, feedback and salaries. With a **payload codec**, all of that is encrypted **before it leaves our process**: the server only stores ciphertext.

`src/hireflow/codec.py`:
- AES-256-GCM, with a random 12-byte nonce per payload.
- Metadata `encoding: binary/encrypted` and `encryption-key-id: hireflow-key-1`. The key ID allows key rotation later: keep old keys to decode, and use the new one to encode.
- Every client and worker uses it, through `client.connect()` → `data_converter(key)`.

The key is `HIREFLOW_ENCRYPTION_KEY` in `.env`. Losing it means losing the data in running workflows.

## Codec server

The Temporal UI can't decrypt by itself. The API exposes `POST /codec/decode` and `/codec/encode` (`api/app.py`), with CORS allowed for the UI's origin. In the Temporal UI, open **Data Encoder** (the glasses icon) and enter `http://localhost:8000/codec`. Payloads now show as readable JSON, **in your browser only**.

## What isn't encrypted

Workflow IDs, search attributes, activity names, summaries and error messages. So HireFlow keeps names and emails out of IDs (the candidate ID uses a hash of the email) and out of search attributes.
