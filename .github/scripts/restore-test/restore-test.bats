#!/usr/bin/env bats
# Tests for restore-test.sh, with gcloud stubbed. No test reaches Google
# Cloud. The stub records every call, and answers from variables:
#
#   PROBE_STATUS    exit status of the probe's backup request (1: refused)
#   BACKUP_LINE     what listing the backups prints
#   CHECK_STATUS    exit status of the admin job's restore-check
#   STICKY          when set, deleting an instance leaves it in place
#   LEFT            what listing labelled instances prints
#   CORRUPT         when set, a version copied back comes back changed
#
# For the file test, the stub keeps object versions as files in the test's
# folder: gen-<n> holds each version, and `live` names the live one.

bats_require_minimum_version 1.5.0

setup() {
    script="${BATS_TEST_DIRNAME}/restore-test.sh"
    state="${BATS_TEST_TMPDIR}/state"
    calls="${BATS_TEST_TMPDIR}/gcloud-calls"
    bin="${BATS_TEST_TMPDIR}/bin"

    export PROBE_STATUS=1
    export BACKUP_LINE="1767225600000 2027-05-10T03:00:00.000Z"
    export CHECK_STATUS=0
    export STICKY=""
    export LEFT=""
    export CORRUPT=""
    export STUB_DIR="${BATS_TEST_TMPDIR}"

    mkdir -p "${bin}"
    cat > "${bin}/gcloud" <<'EOF'
#!/usr/bin/env bash
echo "$*" >> "${STUB_DIR}/gcloud-calls"

case "$*" in
    "sql backups create"*) exit "${PROBE_STATUS}" ;;
    "sql backups list"*) echo "${BACKUP_LINE}" ;;
    "sql backups restore"*) exit 0 ;;
    "sql instances describe quill-core-app"*)
        echo "db-custom-1-3840 POSTGRES_17 ENTERPRISE projects/quill-medical-app/global/networks/quill-vpc-app"
        ;;
    "sql instances describe "*"ipAddresses"*) echo "10.20.0.5" ;;
    "sql instances describe "*)
        name="$4"
        [ -f "${STUB_DIR}/exists-${name}" ]
        ;;
    "sql instances create "*) touch "${STUB_DIR}/exists-$4" ;;
    "sql instances delete "*)
        if [ -z "${STICKY}" ]; then
            rm -f "${STUB_DIR}/exists-$4"
        fi
        ;;
    "sql instances list"*) echo "${LEFT}" ;;
    "run jobs execute"*) exit "${CHECK_STATUS}" ;;
    "storage cp "*)
        source="$3"
        count="$(cat "${STUB_DIR}/gen-count" 2>/dev/null || echo 0)"
        next=$((count + 1))
        echo "${next}" > "${STUB_DIR}/gen-count"
        if [[ "${source}" == *"#"* ]]; then
            if [ -n "${CORRUPT}" ]; then
                echo "changed" > "${STUB_DIR}/gen-${next}"
            else
                cp "${STUB_DIR}/gen-${source##*#}" "${STUB_DIR}/gen-${next}"
            fi
        else
            cp "${source}" "${STUB_DIR}/gen-${next}"
        fi
        echo "${next}" > "${STUB_DIR}/live"
        ;;
    "storage objects describe"*) cat "${STUB_DIR}/live" ;;
    "storage cat "*) cat "${STUB_DIR}/gen-$(cat "${STUB_DIR}/live")" ;;
    "storage rm "*)
        target="$3"
        if [[ "${target}" == *"#"* ]]; then
            rm -f "${STUB_DIR}/gen-${target##*#}"
        else
            rm -f "${STUB_DIR}/live"
        fi
        ;;
esac
EOF
    chmod +x "${bin}/gcloud"
    export PATH="${bin}:${PATH}"
}

@test "probe passes when the account is refused on the live instance" {
    run bash "${script}" probe "${state}"

    [ "$status" -eq 0 ]
    grep -q "sql backups create --instance=quill-core-app" "${calls}"
}

@test "probe records that the account was refused" {
    run bash "${script}" probe "${state}"

    [ "$status" -eq 0 ]
    grep -qx "PROBE=refused" "${state}"
}

@test "probe fails when the account may act on the live instance" {
    export PROBE_STATUS=0

    run bash "${script}" probe "${state}"

    [ "$status" -eq 1 ]
    [[ "$output" == *"IAM condition is not holding"* ]]
}

@test "restore makes the copy, restores the newest backup and checks it" {
    run bash "${script}" restore "${state}" 4242

    [ "$status" -eq 0 ]
    grep -q "^sql instances create quill-restore-test-[0-9]\{8\}-4242 " "${calls}"
    grep -q "sql backups restore 1767225600000 --restore-instance=quill-restore-test-" "${calls}"
    grep -q -- "--backup-instance=quill-core-app" "${calls}"
    grep -q "RESTORE_DB_HOST=10.20.0.5" "${calls}"
    grep -qx "CHECK=passed" "${state}"
    grep -qx "BACKUP_ID=1767225600000" "${state}"
}

@test "the copy is private, in London, and shaped like the live instance" {
    run bash "${script}" restore "${state}" 4242

    [ "$status" -eq 0 ]
    create="$(grep "^sql instances create" "${calls}")"
    [[ "${create}" == *"--region=europe-west2"* ]]
    [[ "${create}" == *"--no-assign-ip"* ]]
    [[ "${create}" == *"--network=projects/quill-medical-app/global/networks/quill-vpc-app"* ]]
    [[ "${create}" == *"--tier=db-custom-1-3840"* ]]
    [[ "${create}" == *"--database-version=POSTGRES_17"* ]]
    [[ "${create}" == *"--labels=purpose=restore-test"* ]]
}

@test "restore never names the live instance as the one to restore into" {
    run bash "${script}" restore "${state}" 4242

    [ "$status" -eq 0 ]
    run ! grep -q -- "--restore-instance=quill-core-app" "${calls}"
}

@test "a failing check fails the run, after recording the times" {
    export CHECK_STATUS=1

    run bash "${script}" restore "${state}" 4242

    [ "$status" -eq 1 ]
    grep -qx "CHECK=failed" "${state}"
    grep -q "^RESTORED=" "${state}"
    grep -q "^CHECKED=" "${state}"
}

@test "no backup found fails before anything is made" {
    export BACKUP_LINE=""

    run bash "${script}" restore "${state}" 4242

    [ "$status" -eq 1 ]
    run ! grep -q "sql instances create" "${calls}"
}

@test "restore needs a run id" {
    run bash "${script}" restore "${state}"

    [ "$status" -eq 2 ]
    [[ "$output" == *"No run id given"* ]]
}

@test "teardown deletes the copy and proves it is gone" {
    bash "${script}" restore "${state}" 4242

    run bash "${script}" teardown "${state}"

    [ "$status" -eq 0 ]
    grep -q "^sql instances delete quill-restore-test-" "${calls}"
    grep -q "^DELETED=quill-restore-test-" "${state}"
    grep -qx "NONE_LEFT=yes" "${state}"
}

@test "teardown fails when the copy is still there after deleting" {
    bash "${script}" restore "${state}" 4242
    export STICKY=1

    run bash "${script}" teardown "${state}"

    [ "$status" -eq 1 ]
    [[ "$output" == *"still exists"* ]]
}

@test "teardown fails when another labelled instance is left" {
    export LEFT="quill-restore-test-20260101-1"

    run bash "${script}" teardown "${state}"

    [ "$status" -eq 1 ]
    [[ "$output" == *"remain"* ]]
}

@test "teardown with nothing made still checks nothing is left" {
    run bash "${script}" teardown "${state}"

    [ "$status" -eq 0 ]
    run ! grep -q "sql instances delete" "${calls}"
    grep -q "^sql instances list" "${calls}"
}

@test "teardown refuses to delete an instance not named as a copy" {
    echo "COPY=quill-core-app" > "${state}"

    run bash "${script}" teardown "${state}"

    [ "$status" -eq 1 ]
    [[ "$output" == *"Refusing 'quill-core-app'"* ]]
    run ! grep -q "sql instances delete" "${calls}"
}

@test "an unknown step is refused" {
    run bash "${script}" rollback "${state}"

    [ "$status" -eq 2 ]
}

@test "files brings a deleted, overwritten canary back and removes it" {
    run bash "${script}" files "${state}" 4242

    [ "$status" -eq 0 ]
    grep -qx "FILES=passed" "${state}"
    grep -q "storage cp [^ ]*#1 gs://quill-passports-app/restore-test/canary-4242" "${calls}"
    run ! compgen -G "${BATS_TEST_TMPDIR}/gen-[0-9]*"
}

@test "files touches nothing outside the restore-test folder" {
    run bash "${script}" files "${state}" 4242

    [ "$status" -eq 0 ]
    run ! grep -E "gs://" <(grep -o "gs://[^ ]*" "${calls}" | grep -v "^gs://quill-passports-app/restore-test/canary-4242")
}

@test "files fails when the canary comes back changed, and still cleans up" {
    export CORRUPT=1

    run bash "${script}" files "${state}" 4242

    [ "$status" -eq 1 ]
    grep -qx "FILES=failed" "${state}"
    run ! compgen -G "${BATS_TEST_TMPDIR}/gen-[0-9]*"
}

@test "files needs a run id" {
    run bash "${script}" files "${state}"

    [ "$status" -eq 2 ]
}

@test "the record gives every field after a good run" {
    local summary="${BATS_TEST_TMPDIR}/summary.md"
    bash "${script}" probe "${state}"
    bash "${script}" restore "${state}" 4242
    bash "${script}" files "${state}" 4242
    bash "${script}" teardown "${state}"

    run bash "${script}" record "${state}" "${summary}" "https://example.test/runs/4242"

    [ "$status" -eq 0 ]
    grep -q "^# Backup restore test, " "${summary}"
    grep -q "Run\*\* - https://example.test/runs/4242" "${summary}"
    grep -q "Backup used\*\* - 1767225600000, taken 2027-05-10T03:00:00.000Z" "${summary}"
    grep -q "Restore time\*\* - [0-9]* minutes" "${summary}"
    grep -q "Recovery time, to the check passing\*\* - [0-9]* minutes" "${summary}"
    grep -q "Within the one week target\*\* - yes" "${summary}"
    grep -q "refused on the live database\*\* - yes" "${summary}"
    grep -q "passed every check\*\* - yes" "${summary}"
    grep -q "came back from its versions\*\* - yes" "${summary}"
    grep -q "Copy deleted\*\* - quill-restore-test-" "${summary}"
    grep -q "No restore test instance left\*\* - yes" "${summary}"
}

@test "the record says no, and not reached, after a run that stopped early" {
    local summary="${BATS_TEST_TMPDIR}/summary.md"
    export PROBE_STATUS=0
    bash "${script}" probe "${state}" || true

    run bash "${script}" record "${state}" "${summary}" "https://example.test/runs/1"

    [ "$status" -eq 0 ]
    grep -q "Restore time\*\* - not reached" "${summary}"
    grep -q "Within the one week target\*\* - no" "${summary}"
    grep -q "refused on the live database\*\* - no" "${summary}"
    grep -q "passed every check\*\* - no" "${summary}"
}

@test "the record holds nothing that looks like an email address" {
    local summary="${BATS_TEST_TMPDIR}/summary.md"
    bash "${script}" restore "${state}" 4242

    run bash "${script}" record "${state}" "${summary}" "https://example.test/runs/4242"

    [ "$status" -eq 0 ]
    run ! grep -q "@" "${summary}"
}

@test "record needs a summary file and a run link" {
    run bash "${script}" record "${state}" "${BATS_TEST_TMPDIR}/summary.md"

    [ "$status" -eq 2 ]
}
