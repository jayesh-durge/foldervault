# FolderVault Engineering Audit

Audit date: 2026-12-24. Scope is the current working tree and commands executable in this Linux workspace. This is not a certification of all target operating systems.

## A. Executive summary

FolderVault is a small Python desktop utility that delegates cryptography and mounting to gocryptfs on Linux and cppcryptfs/Dokany on Windows. It has useful transactional staging and rollback logic, but platform confidence is uneven. Linux gocryptfs initialization was exercised against a real binary; the real mounted lifecycle was skipped in the local run without `/dev/fuse`. Windows CI passed installer checks and the cross-process lock test, but Windows vault-engine and live Explorer behavior remain unverified. Production readiness is **not established**.

Changes add backend command tests, repeated credential-preservation assertions, real gocryptfs initialization coverage, malformed marker path validation, recovery for the interruption between the two restore renames, per-folder process locks, state-driven Linux labels, and install/uninstall wrappers. Windows dependency installation is not implemented: its script only checks presence and prints official sources for missing dependencies. GitHub Actions on Windows passed the installer job and the full 40-test suite, including the child-process contention test; this does not verify cppcryptfs/Dokany vault mounting or live Explorer context-menu activation.

## B. Repository and architecture

See [docs/AUDIT.md](docs/AUDIT.md) for the component map. Python package `foldervault/` contains state/lifecycle, OS backend, CLI routing, shared menu detection and GTK/Tk UIs. `integrations/` contains Linux FM hooks and the Windows windowless launcher. `scripts/` contains native dependency and app installers. `tests/` uses `unittest`. CI is GitHub Actions.

There is no database, ORM, SQL dependency, schema, or migration. Persistent state is the engine vault/config and `.foldervault.json` layout marker. Password verification and cryptography are delegated to the external engine.

## C. Implementation audit

- `core.py`: stages/copies input, compares deterministic SHA-256 manifests, and attempts rollback. Marker shape and path components are now validated. Actual gocryptfs mount rollback remains untested here.
- `backends.py`: Linux passes password through an inherited pipe descriptor; Windows passes it to cppcryptfsctl stdin. New tests verify command construction and error/retry semantics, but they mock subprocesses.
- `menu.py` and Linux FM hooks: derive action from current filesystem/mount state. Hooks were exercised with API stubs. Live menu activation is unverified.
- Windows Explorer launcher and scripts: GitHub Actions ran PowerShell syntax checks, user-scoped install/verify/uninstall, and the full unittest suite. No real Explorer UI or Dokany/cppcryptfs vault lifecycle was tested.
- Installers: Linux install/verify/uninstall executed in a disposable HOME; clean-container CI install jobs passed for Arch, Ubuntu 24.04, Fedora, openSUSE Tumbleweed, and Alpine. Windows CI passed per-user install/verify/uninstall checks. Dependency package availability varies by distro; unsupported package-manager mappings must fail clearly.

## D. Independent testing report

Local `python -B -m unittest discover -s tests -v`: 40 tests, 39 passed, 1 skipped (real FUSE lifecycle); `git diff --check` passed. GitHub Actions passed the Linux unit/static job, all five clean-container install jobs, and the Windows install/verify/tests job. Full details: [TESTING_REPORT.md](TESTING_REPORT.md).

## E. Security findings

| ID | Finding | Severity | Status |
|---|---|---:|---|
| S-01 | Marker JSON could be valid but wrong-shaped, crashing state detection | Medium | Fixed and regression-tested |
| S-02 | Marker name could contain path separators and influence sibling path selection | Medium | Fixed and regression-tested |
| S-03 | Password transport appears outside argv; Linux verified against real init, Windows only mocked | Medium | Partially verified |
| S-04 | Windows installer does not verify manually installed dependency publisher/signature/version provenance; it does not download dependencies | Medium | Open; dependency acquisition and provenance remain outside the installer |
| S-05 | No durable operation journal; recovery covers only interruption between the two restore renames | Medium | OPEN |

No finding here establishes compromise of gocryptfs or cppcryptfs cryptography. The project delegates those properties to external tools and has not independently audited their implementations.

## F. Filesystem compatibility

No mounted end-to-end test was possible. ext4, Btrfs, XFS, F2FS, ZFS, NTFS, exFAT and FAT32 are therefore **NOT TESTED** for complete FolderVault lifecycle. See [COMPATIBILITY_REPORT.md](COMPATIBILITY_REPORT.md) for exact status and a reproducible matrix procedure. Accessing a filesystem is not evidence that metadata and rename semantics are compatible.

## G. File-manager compatibility

Nautilus, Nemo, Caja, Dolphin, Thunar and Windows Explorer are at best **PARTIALLY VERIFIED**: source/stub/static checks and CI installer registration only, not actual desktop interactions. The app’s state detection is filesystem based, so different file managers share the same core state, but that does not prove hook API compatibility.

## H-I. Installation and removal

Linux source-tree install/verify/uninstall were run in a disposable home. Install wrappers exist at repository root. Linux integration setup is conditional on detected managers. The Linux uninstaller removes named app/integration paths and edits only the FolderVault Thunar action. Windows CI ran per-user install/verify/uninstall. These checks do not establish live file-manager behavior or a Windows vault lifecycle. No app database or vault data is deleted by ordinary uninstallation. Details: [INSTALLATION_AUDIT.md](INSTALLATION_AUDIT.md).

## J. Performance

No representative performance benchmark was run. Existing migration computes SHA-256 and copies every regular file, so cost scales with total bytes and file count. No CPU, RAM or disk-I/O measurements are claimed.

## K. Code quality

Python compilation, unittest, Bash syntax and whitespace checks pass. No coverage percentage is claimed. No configured linter, type checker, dependency scanner, or reproducible binary build exists. `pytest` is not a declared dependency; tests use stdlib `unittest`.

## L. Modified files

- `foldervault/core.py`: reject non-dict markers and path-like marker names.
- `foldervault/menu.py`: requested Lock Folder/Unlock Folder labels.
- `scripts/linux/install.sh`: conditional integrations and install replacement behavior.
- `scripts/linux/uninstall.sh`, root wrappers: Linux remove/install entry points.
- `install.ps1`, `uninstall.ps1`: Windows wrappers.
- `integrations/thunar/install_action.py`: XDG config path support.
- `tests/test_core.py`, `tests/test_integrations.py`, `tests/test_real_gocryptfs.py`: regression/backend/real-init checks.
- `.github/workflows/ci.yml`: install gocryptfs for real initialization test.
- `docs/AUDIT.md` and the reports in this directory: evidence and limits.

## M. Remaining issues

High: no Windows engine lifecycle or trusted automatic dependency installation. Medium: no current-code real FUSE lifecycle in the local run, no full journal (SEC-05 remains open), no password change feature, no live FM session tests, no filesystem matrix, and no stress/performance measurements. Windows process locking and installer mechanics are CI-tested; real Windows vault behavior is NOT TESTED.

## N. Production readiness

| Area | Status |
|---|---|
| Functional correctness | PARTIALLY VERIFIED |
| Security | PARTIALLY VERIFIED |
| Data integrity | PARTIALLY VERIFIED |
| Filesystem compatibility | NOT TESTED |
| File-manager integration | PARTIALLY VERIFIED |
| Installation | PARTIALLY VERIFIED |
| Uninstallation | PARTIALLY VERIFIED |
| Performance | NOT TESTED |
| Maintainability | PARTIALLY VERIFIED |
| Documentation | PARTIALLY VERIFIED |

The project should not be described as production-ready until real mounted lifecycle tests, Windows engine tests, actual FM activation tests, trusted dependency verification and crash-recovery evidence exist.
