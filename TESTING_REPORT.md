# FolderVault Testing Report

## Current run

Command: `python -B -m unittest discover -s tests -v`

Result: 40 tests run, 39 passed, 1 skipped, 0 failed. The skip is
`test_real_encrypt_unlock_relock_cycle_preserves_engine_config`, because this
Linux environment has no `/dev/fuse`. The real gocryptfs lifecycle passed on a
different machine previously, but is not counted as verified for the current
code because this run skipped it. The real gocryptfs initialization test ran
and passed.

Command: `git diff --check`

Result: passed with no whitespace errors.

## Relevant regression evidence

| Scenario | Result | Evidence |
|---|---|---|
| Lock from hidden cipher path with absent plain path and empty recovery placeholder | PASS | `test_lock_from_hidden_path_after_interrupted_restore_returns_plain` verifies the cipher is restored at the plain path and the returned path exists |
| Interrupted restore recovery and idempotence | PASS | `test_interrupted_lock_rename_recovers_and_is_idempotent` |
| Non-empty destination is preserved | PASS | `test_interrupted_lock_recovery_preserves_non_empty_destination` |
| Recovery followed by unlock | PASS | `test_interrupted_lock_can_be_unlocked_after_recovery` |
| Cross-process operation lock contention and release after child kill | PASS on this Linux host | `test_second_process_is_refused_during_folder_operation` |
| Hidden-path recovery returns plain path for lock/unlock | PASS | `test_hidden_path_recovery_unlock_and_lock_return_plain_path` |
| Real gocryptfs mounted lifecycle | NOT RUN in current run | Skipped because `/dev/fuse` is unavailable |
| Windows process lock contention | PASS on Windows CI | `test_second_process_is_refused_during_folder_operation` passed in the Windows `Run unit test suite` step; the complete Windows job passed |
| Windows installer install/verify/uninstall | PASS on Windows CI | Per-user installer and registry checks passed; this does not test a live Explorer context menu |
| Windows Explorer, cppcryptfs, Dokany vault lifecycle | NOT TESTED | Requires a Windows host with the driver and engine |

## Installer evidence

The Windows CI job passed PowerShell parsing, installer dry-run (with dependency
checks explicitly skipped for that app-only dry-run), per-user install and
verify, the full unittest suite, and uninstall. The dependency checker test
asserts that `install_deps.ps1` is read-only and requires Dokany 2.3. CI did not
install cppcryptfs or Dokany and did not perform a real Windows vault lifecycle
or live Explorer menu operation. Clean-container Linux install CI passed for
Arch, Ubuntu 24.04, Fedora, openSUSE Tumbleweed, and Alpine.

## Limits

No coverage percentage is reported. No filesystem compatibility matrix,
stress benchmark, disk-full injection, or actual Windows vault lifecycle was
run in this environment. Mocked engine tests are labeled in test names and
must not be treated as platform verification.
