# Signet Syscall, IPC & `.signet.caps` Specification

> **Status note:** `READ`, `WRITE`, `STAT`, `LIST`, `SPAWN`, `PS`, and `.signet.caps` (`PT_SIGNET_CAPS`) are implemented today; `WALK`, `OPEN`, `CREATE`, `CLOSE`, and `sring` async rings are the next-stage target interface.

**Signet** uses a **Hybrid capability model** atop raw seL4:
- **Fuchsia-style foundation:** every OS object is an unforgeable, badged seL4 Endpoint capability (plus optional shared-memory frame for bulk data). Zero ambient authority.
- **Plan 9-style ergonomics:** filesystems, devices (`/dev/console`, `/dev/blk`), and synthetic services (`/proc`) all speak one unified **8-operation typed capability protocol** and mount into per-process namespaces.
- **Declarative ELF64 capability manifests (`.signet.caps`):** every executable declares the exact capabilities it requests inside a `PT_SIGNET_CAPS` (`0x6553474E`) ELF64 program header.

---

## 1. Declarative Capability Manifest (`.signet.caps`)

Each Signet ELF64 binary carries a `PT_SIGNET_CAPS` (`0x6553474E`, `PF_R`) segment containing:

```text
Header (16 bytes, little-endian):
  magic:   u32 = 0x434E4753 ("SGNC")
  version: u32 = 1
  count:   u32 = N
  flags:   u32 = 0

Entry[i] (16 bytes each):
  cslot:   u32   Target CSlot in the child's attenuated CSpace (1..15)
  cap_id:  u32   Requested capability kind:
                   1 = CONSOLE (uartd)
                   2 = VFS     (vfsd)
                   3 = DONE    (completion notification ep)
                   4 = PROCMGR (dynamic spawner)
  rights:  u32   Requested rights bitmask (1 = RO, 2 = WO, 3 = RW)
  _pad:    u32   Reserved (0)
```

When `procmgr` spawns a binary, it mints **only the intersection** of `(requested by .signet.caps) ∩ (granted by caller policy)` into a fresh, attenuated CNode.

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
| `1` | `WALK` | `len`, inline `name` | `cap` |
| `2` | `OPEN` | `mode` (`1=RO`, `2=RW`, `4=CREATE`) | `stream_cap` |
| `3` | `READ` | `offset`/`name_len`, `max_len` | `n_bytes`, inline `data` |
| `4` | `WRITE` | `offset`/`name_len`, `len`, inline `data` | `n_written` |
| `5` | `STAT` | — | `kind`, `size`, `rights` |
| `6` | `LIST` | `cursor` | `n_bytes`, inline `entries` |
| `7` | `CREATE` | `kind`, `len`, inline `name` | `node_cap` |
| `8` | `CLOSE` | — | — |
| `16` | `SPAWN` | `name_len`, inline `app_name` (on `procmgr`) | `status` |

### Status Codes
- `0`: `OK`
- `1`: `ERR_INVALID_OP`
- `2`: `ERR_NOT_FOUND`
- `3`: `ERR_PERM_DENIED`
- `4`: `ERR_WOULD_BLOCK`
- `5`: `ERR_IO`
