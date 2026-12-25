# FolderVault Compatibility Report

## Filesystems

No filesystem below was tested with a real mounted FolderVault lifecycle in this environment. All are **NOT TESTED**; do not infer support from general OS access.

| Filesystem | Environment | Encryption | Decryption | Metadata | Status |
|---|---|---|---|---|---|
| ext4 | Linux | — | — | — | NOT TESTED |
| Btrfs | Linux | — | — | — | NOT TESTED |
| XFS | Linux | — | — | — | NOT TESTED |
| F2FS | Linux | — | — | — | NOT TESTED |
| ZFS | Linux | — | — | — | NOT TESTED |
| NTFS | Linux driver | — | — | — | NOT TESTED |
| exFAT | Linux | — | — | — | NOT TESTED |
| FAT32 | Linux | — | — | — | NOT TESTED |
| NTFS | Windows | — | — | — | NOT TESTED |
| exFAT | Windows | — | — | — | NOT TESTED |
| FAT32 | Windows | — | — | — | NOT TESTED |

## File managers

| File manager | Platform | Integration check | Context menu live | Operations | Status |
|---|---|---|---|---|---|
| Nautilus | Linux | Python API stub | No | No | PARTIALLY VERIFIED |
| Nemo | Linux | Python API stub | No | No | PARTIALLY VERIFIED |
| Caja | Linux | Python API stub | No | No | PARTIALLY VERIFIED |
| Dolphin | Linux | Desktop entry/static installer | No | No | PARTIALLY VERIFIED |
| Thunar | Linux | XML install/idempotence | No | No | PARTIALLY VERIFIED |
| Explorer | Windows | Launcher and CI registry install | No | No | PARTIALLY VERIFIED |

## Reproduction procedure

For each Linux filesystem: use a disposable VM with `/dev/fuse`, install gocryptfs and FolderVault, create a test tree with binary/zero-byte/hidden/Unicode/long-name files, hash all regular files, run encrypt → lock → wrong-password unlock → correct unlock → modify → lock → unlock, compare hashes, inspect metadata and permissions, and repeat after reboot. Record mount options and filesystem driver versions.

For Windows, repeat on disposable NTFS/exFAT/FAT32 volumes with cppcryptfs and Dokany, including long-path policy and ACL/alternate-stream checks. For each file manager, install its matching plugin version, restart the manager, verify menu visibility and paths with spaces/Unicode, perform a real lifecycle, then uninstall and verify unrelated config remains.
