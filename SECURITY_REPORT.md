# FolderVault Security Report

## Threat boundary

FolderVault delegates cryptography and password verification to gocryptfs or cppcryptfs. While unlocked, plaintext is intentionally available to the logged-in user and processes with the user’s access. This is folder encryption at rest, not protection from a compromised logged-in account.

## Findings

| ID | Severity | Finding | Location | Status |
|---|---|---|---|---|
| SEC-01 | Medium | Marker JSON arrays/scalars could crash callers expecting a mapping | `foldervault/core.py:read_marker` | Fixed; regression test |
| SEC-02 | Medium | Marker `name` could contain separators and redirect inferred mount path | `foldervault/core.py:plain_for_hidden_cipher` | Fixed; regression test |
| SEC-03 | Medium | Linux password transport uses inherited pipe; Windows uses stdin, avoiding argv | `foldervault/backends.py` | Linux real init and Windows command tests passed; Windows real engine/log behavior unverified |
| SEC-04 | Medium | Windows dependency provenance is not verified by FolderVault; users must obtain and install dependencies manually | `scripts/windows/install_deps.ps1` | Open; automatic installation and download were removed, but manual acquisition is outside FolderVault verification |
| SEC-05 | Medium | No durable journal for power-loss recovery across migration and mount transitions; recovery covers only interruption between the two restore renames | `foldervault/core.py` | OPEN |

## Reproduction and remediation

SEC-01: create `.foldervault.json` containing `[]` beside a valid cipher config and query state. Previously `.get()` on a list raised; `read_marker` now returns `None` for non-dicts. Test: `test_corrupt_marker_cannot_crash_or_redirect_state_detection`.

SEC-02: set marker JSON `{"name":"../outside"}` or a backslash path. Previously marker data entered `Path.with_name`; now only a single safe component is accepted and inferred name is used otherwise. Same regression test.

SEC-03 was not treated as fully resolved on Windows: Windows CI passed process-lock contention and installer checks, but mocked subprocess calls cannot prove cppcryptfsctl does not log stdin or establish real engine behavior.

SEC-04: `install_deps.ps1` is now a read-only dependency checker. It does not use GitHub, winget, choco, scoop, download commands, or process launch commands. Missing dependencies are reported with version and official release page and produce a non-zero exit. FolderVault does not automatically install or verify manually downloaded packages.

SEC-05 remains open. Current recovery handles only the known state after moving the empty mount directory aside and before moving the hidden cipher directory to the plain path. It is not a durable journal and does not establish crash consistency for other migration, mount, copy, or power-loss windows.

## Additional limitations

No independent cryptographic implementation audit was performed. No claims are made about specific cipher/KDF parameters beyond the external engine boundary. Memory zeroization, malware resistance, malicious same-user processes, Windows driver trust, and backup/recovery key management are not verified. Windows CI tested process locking and installer mechanics; real cppcryptfs/Dokany security and vault lifecycle remain NOT TESTED.
