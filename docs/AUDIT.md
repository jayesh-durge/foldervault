# FolderVault architecture and verification audit

Audit scope: repository revision present on 2026-12-22, plus the changes in
this working tree. This report separates automated checks from checks that
require a real desktop session or Windows encryption driver.

## Architecture

- Python 3.9+ package with a CLI entry point and GTK4/Tkinter password UIs.
- Linux uses the `gocryptfs` command line program and FUSE. Windows uses
  `cppcryptfsctl.exe`, the cppcryptfs tray process, and Dokany.
- Linux file-manager hooks are Nautilus, Nemo, and Caja Python extensions,
  Dolphin service-menu desktop entries, and a Thunar `uca.xml` action.
- Windows Explorer is registered per-user under
  `HKCU\Software\Classes\Directory\shell\FolderVault` and launches a
  windowless Python script.
- Operations stage the source directory, initialize/mount an engine vault,
  copy and SHA-256 verify data, then move the encrypted directory to a hidden
  sibling. Unlock reverses the layout. Lock flushes/unmounts and restores the
  encrypted directory. Markers describe layout; the engine config is the
  persistent credential-bearing cryptographic configuration.

## Database and metadata

There is **no database**, ORM, SQL dependency, schema, or migration history in
the repository. Database requirements do not apply to this architecture and
no database has been introduced. Filesystem state is authoritative:

- `gocryptfs.conf` is created and managed by gocryptfs/cppcryptfs.
- `.foldervault.json` is a small layout marker with format, folder name,
  mountpoint name, state, creation time, and engine name.
- No plaintext password is written by FolderVault to a database, marker, or
  log. Linux sends it through an inherited pipe descriptor. Windows sends it
  over standard input to cppcryptfsctl. External engine behaviour remains a
  dependency that needs real platform integration testing.

There are no database consistency or migration tests because there is no
database. The marker is not a password verifier and does not decide whether
the engine accepts a password.

## Lifecycle and password preservation

Expected transitions are `normal -> locked_inplace -> unlocked_inplace ->
locked_inplace`. A legacy detached layout and an unmounted hidden vault are
also recognized. Re-locking does not call engine initialization; it unmounts
the existing vault and renames it. The tests now compare the exact engine
config bytes before and after repeated lock/unlock operations and verify a
wrong password leaves the locked config in place.

Marker reads now reject non-object JSON. Marker names are validated as a
single path component before they are used to select a sibling path. Invalid
names fall back to the hidden directory's encoded name.

## Security and reliability findings

- Password transport in the FolderVault command construction avoids putting
  passwords in command arguments. A real gocryptfs initialization test checks
  that the literal password is absent from its config and that config
  permissions exclude group and other users.
- Key derivation and encryption are delegated to gocryptfs/cppcryptfs; this
  repository does not implement or independently certify those algorithms.
- While unlocked, plaintext is intentionally accessible at the selected
  mountpoint. This is not a screen lock or an access-control boundary against
  the logged-in user or processes running as that user.
- Core migration deliberately rejects symlinks and special files. This avoids
  silently following links, but users with those contents need a documented
  migration path before use.
- Locking depends on the engine unmount succeeding. The code retries transient
  failures and refuses to replace a non-empty unmounted directory. FUSE/driver
  crash recovery and disk-full fault injection remain unverified here.
- There is no transactional database or durable operation journal. Recovery
  currently covers only interruption between the two restore renames, inferred
  from the encrypted directory, sibling layout, mount state, and marker. Other
  migration and mount crash windows are not covered; SEC-05 remains open.
- Explicit password change is not implemented. Ordinary lock/unlock preserves
  the engine config; changing credentials must be done through a separately
  designed and tested operation before that feature is advertised.

## Test coverage and evidence

The unittest suite covers core lifecycle with a filesystem mock, rollback,
Linux and Windows backend command contracts, path decoding, file-manager
extension callbacks through API stubs, installer output, and Windows launcher
behaviour with stub modules. A real gocryptfs initialization check runs when
the binary is installed. A real FUSE lifecycle test is present and skips when
`/dev/fuse` is unavailable.

The following are **not** proven by mocked tests: real Nautilus/Nemo/Caja/
Dolphin/Thunar menu activation, a Windows Explorer desktop session, cppcryptfs
mounting, Dokany behaviour, or Windows PowerShell installer execution on this
host. CI parses/runs some platform-specific installer checks, but it does not
provide actual file-manager desktop sessions or cppcryptfs/Dokany vault
mounting.

Run the portable checks with:

```sh
python -B -m unittest discover -s tests -v
python -B -m compileall -q foldervault integrations tests
bash -n scripts/linux/install.sh scripts/linux/install_deps.sh
git diff --check
```

When Linux FUSE is available, the same unittest command also runs the real
gocryptfs lock/unlock/re-lock test. No coverage percentage is reported because
the repository has no coverage instrumentation or configured coverage tool;
test count is not a substitute for line or branch coverage.

## Platform status

| Platform/integration | Status | Evidence in this environment |
| --- | --- | --- |
| Linux core and gocryptfs initialization | PARTIAL | Unit tests plus real engine init; FUSE device absent |
| Linux gocryptfs mounted lifecycle | NOT TESTED for current code | Integration test skipped in this run: no `/dev/fuse`; an earlier run on another machine is not evidence for this revision |
| Nautilus | PARTIAL | Stubbed API callback tests; no live GNOME Files session |
| Nemo | PARTIAL | Stubbed API callback tests; no live Cinnamon session |
| Caja | PARTIAL | Stubbed API callback tests; no live MATE session |
| Dolphin | PARTIAL | Desktop entry and installer checks; no live KDE session |
| Thunar | PARTIAL | `uca.xml` generation and idempotence checks; no live XFCE session |
| Windows File Explorer integration setup | PARTIAL | Windows CI install/verify/uninstall and registry checks passed; no live Explorer context menu tested |
| cppcryptfs/Dokany vault lifecycle | NOT TESTED | Windows CI did not install the driver/engine or mount a real vault |

Production readiness is not established by these tests. In particular, real
FUSE lifecycle, Windows engine lifecycle, actual desktop menu activation, and
crash/power-loss recovery need platform-run evidence.
