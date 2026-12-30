# Landin-OS Syscall & IPC Protocol

Landin-OS uses a **Hybrid capability model** atop raw seL4:
- **Fuchsia-style foundation:** every OS object is an unforgeable, badged seL4 Endpoint capability (plus optional shared-memory frame for bulk data). No ambient authority.
- **Plan 9-style ergonomics:** filesystems, devices (`/dev/console`, `/dev/blk`), and synthetic services (`/proc`) all speak one unified **8-operation typed capability protocol** and mount into per-process namespaces.

---

## 1. Standard Process CSpace Layout

A newly spawned process receives only the capabilities its parent explicitly minted:

| CSlot | Name | Purpose |
| :--- | :--- | :--- |
| `1` | `proc_ep` | Process control (exit, self-info) |
| `2` | `ns_ep` | Root namespace / mount table |
| `3` | `console_ep` | Console stream (optional, if granted) |
| `4+` | *granted caps* | Explicit directory/service capabilities (e.g. `--ro /src`, `--rw /tmp`) |

---

## 2. IPC Message Framing

All requests use `seL4_Call` on the target capability:
- `mr0`: opcode (`u64`)
- `mr1..mr3`: scalar arguments
- `IPCBuffer.msg[4..]`: inline byte payload (up to 896 bytes) for small reads/writes/names
- Reply `mr0`: status (`0` = `OK`, nonzero = error code)
- Reply `mr1..mr3`: scalar return values
- Reply `IPCBuffer.msg[4..]`: inline return payload

---

## 3. The 8-Operation Capability Protocol

| Opcode | Name | Request (`mr1..`) | Reply (`mr0` = status, `mr1..`) |
| :--- | :--- | :--- | :--- |
| `1` | `WALK` | `len`, inline `name` | `cap` (transferred or badged child cap) |
| `2` | `OPEN` | `mode` (`1=RO`, `2=RW`, `4=CREATE`) | `stream_cap` |
| `3` | `READ` | `offset`, `max_len` | `n_bytes`, inline `data` |
| `4` | `WRITE` | `offset`, `len`, inline `data` | `n_written` |
| `5` | `STAT` | — | `kind`, `size`, `rights` |
| `6` | `LIST` | `cursor` | `next_cursor`, `count`, inline `entries` |
| `7` | `CREATE` | `kind`, `len`, inline `name` | `node_cap` |
| `8` | `CLOSE` | — | — |

### Status Codes
- `0`: `OK`
- `1`: `ERR_INVALID_OP`
- `2`: `ERR_NOT_FOUND`
- `3`: `ERR_PERM_DENIED`
- `4`: `ERR_WOULD_BLOCK`
- `5`: `ERR_IO`
