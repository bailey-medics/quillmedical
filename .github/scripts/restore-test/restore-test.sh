#!/usr/bin/env bash
# Restores the newest backup of the core database into a throwaway
# instance, checks it with the admin job, and deletes it.
#
# Usage: restore-test.sh <step> <state file> [<run id>]
#        restore-test.sh record <state file> <summary file> <run link>
#
#   probe     Fails unless this account is refused admin rights on the
#             live instance. Run first: it proves the IAM condition in
#             infra/restore-test.tf holds before anything is restored.
#   restore   Makes the copy, restores the newest backup into it, and
#             runs the admin job's restore-check against it. Needs the
#             run id, which goes in the copy's name.
#   files     Proves object versioning brings a file back, on a canary
#             object under restore-test/ in the passports bucket. Never
#             touches a real passport. Needs the run id.
#   teardown  Deletes the copy, and fails unless it is gone. Run it
#             whether the steps before it passed or failed.
#   record    Appends the run's record, as markdown, to the summary file,
#             such as the job summary. It names no user and gives no
#             count, because the job summary of a public repository is
#             public.
#
# The steps share what they learn through the state file, one KEY=value
# per line: the copy's name, the backup used and the times taken.
#
# Safe to run teardown more than once: a copy already gone counts as gone.
set -euo pipefail

# shellcheck source=../shared/logging.sh
source "$(dirname "${BASH_SOURCE[0]}")/../shared/logging.sh" "restore-test"

readonly PROJECT="quill-medical-app"
readonly REGION="europe-west2"
readonly LIVE_INSTANCE="quill-core-app"
readonly ADMIN_JOB="quill-admin-app"
readonly COPY_PREFIX="quill-restore-test-"
readonly COPY_LABEL="purpose=restore-test"
readonly PASSPORT_BUCKET="quill-passports-app"
readonly CANARY_FOLDER="restore-test"

# The business continuity plan allows App production to be down for up to
# a week. The record states the recovery time against it.
readonly TARGET_SECONDS=604800

# Appends KEY=value to the state file.
remember() {
    local state="$1"
    local key="$2"
    local value="$3"

    echo "${key}=${value}" >> "${state}"
}

# Prints the last value stored under KEY, or nothing.
recall() {
    local state="$1"
    local key="$2"

    if [ ! -f "${state}" ]; then
        return 0
    fi

    grep "^${key}=" "${state}" | tail -n 1 | cut -d= -f2- || true
}

# Refuses any name that is not a throwaway copy's.
require_copy_name() {
    local name="$1"

    if [[ "${name}" != "${COPY_PREFIX}"* ]] || [ "${name}" = "${LIVE_INSTANCE}" ]; then
        error "Refusing '${name}': a copy's name must start ${COPY_PREFIX}."
        exit 1
    fi
}

# The copy's name, from today's date and the run's id.
copy_name() {
    local run_id="$1"
    local today

    today="$(date -u +%Y%m%d)"

    echo "${COPY_PREFIX}${today}-${run_id}"
}

# Asks for an on-demand backup of the live instance, which needs admin
# rights on it. This account must be refused.
probe() {
    local state="$1"

    if gcloud sql backups create --instance="${LIVE_INSTANCE}" \
        --project="${PROJECT}" --async --quiet >/dev/null 2>&1; then
        remember "${state}" PROBE "allowed"
        error "This account could start a backup of ${LIVE_INSTANCE}, so the IAM condition is not holding. Nothing was restored."
        exit 1
    fi

    remember "${state}" PROBE "refused"
    log "Refused admin rights on ${LIVE_INSTANCE}, as it should be."
}

# Prints an object's generation, the number that names one version of it.
generation_of() {
    local url="$1"

    gcloud storage objects describe "${url}" --format="value(generation)"
}

# Prints the SHA-256 of an object's bytes.
hash_of() {
    local url="$1"

    gcloud storage cat "${url}" | sha256sum | cut -d" " -f1
}

# Writes a canary, overwrites it, deletes it, then brings the first
# version back from the bucket's versions and checks its bytes. Every
# version of the canary is removed at the end, pass or fail.
files() {
    local state="$1"
    local run_id="$2"
    local work_dir="$3"
    local url="gs://${PASSPORT_BUCKET}/${CANARY_FOLDER}/canary-${run_id}"
    local first="${work_dir}/canary-first"
    local second="${work_dir}/canary-second"
    local first_hash
    local first_generation
    local second_generation
    local back_generation
    local back_hash
    local generation

    head -c 64 /dev/urandom | base64 > "${first}"
    head -c 64 /dev/urandom | base64 > "${second}"
    first_hash="$(sha256sum "${first}" | cut -d" " -f1)"

    gcloud storage cp "${first}" "${url}" --quiet
    first_generation="$(generation_of "${url}")"
    gcloud storage cp "${second}" "${url}" --quiet
    second_generation="$(generation_of "${url}")"
    gcloud storage rm "${url}" --quiet

    gcloud storage cp "${url}#${first_generation}" "${url}" --quiet
    back_generation="$(generation_of "${url}")"
    back_hash="$(hash_of "${url}")"

    for generation in "${first_generation}" "${second_generation}" "${back_generation}"; do
        gcloud storage rm "${url}#${generation}" --quiet || true
    done

    if [ "${back_hash}" != "${first_hash}" ]; then
        remember "${state}" FILES "failed"
        error "The canary came back with different bytes."
        exit 1
    fi

    remember "${state}" FILES "passed"
    log "A deleted, overwritten file came back from its versions."
}

# Prints "<id> <time taken>" for the newest successful backup.
newest_backup() {
    gcloud sql backups list \
        --instance="${LIVE_INSTANCE}" \
        --project="${PROJECT}" \
        --filter="status=SUCCESSFUL" \
        --sort-by="~windowStartTime" \
        --limit=1 \
        --format="value(id,windowStartTime)"
}

# Makes an empty instance shaped like the live one: same tier, version and
# edition, in London, on the same private network, with no public address.
make_copy() {
    local name="$1"
    local shape
    local tier
    local version
    local edition
    local network

    require_copy_name "${name}"

    shape="$(gcloud sql instances describe "${LIVE_INSTANCE}" \
        --project="${PROJECT}" \
        --format="value(settings.tier,databaseVersion,settings.edition,settings.ipConfiguration.privateNetwork)")"
    read -r tier version edition network <<< "${shape}"

    gcloud sql instances create "${name}" \
        --project="${PROJECT}" \
        --region="${REGION}" \
        --tier="${tier}" \
        --database-version="${version}" \
        --edition="${edition}" \
        --network="${network}" \
        --no-assign-ip \
        --no-backup \
        --no-deletion-protection \
        --labels="${COPY_LABEL}" \
        --quiet
}

# Prints the copy's private address.
private_address() {
    local name="$1"

    gcloud sql instances describe "${name}" \
        --project="${PROJECT}" \
        --format="value(ipAddresses.filter(type:PRIVATE).ipAddress)" \
        | head -n 1
}

restore() {
    local state="$1"
    local run_id="$2"
    local name
    local backup
    local backup_id
    local backup_taken
    local started
    local restored
    local checked
    local address

    name="$(copy_name "${run_id}")"
    require_copy_name "${name}"
    remember "${state}" COPY "${name}"

    backup="$(newest_backup)"
    read -r backup_id backup_taken <<< "${backup}"
    if [ -z "${backup_id}" ]; then
        error "No successful backup of ${LIVE_INSTANCE} was found."
        exit 1
    fi
    remember "${state}" BACKUP_ID "${backup_id}"
    remember "${state}" BACKUP_TAKEN "${backup_taken}"

    started="$(date -u +%s)"
    remember "${state}" STARTED "${started}"
    make_copy "${name}"

    gcloud sql backups restore "${backup_id}" \
        --restore-instance="${name}" \
        --backup-instance="${LIVE_INSTANCE}" \
        --project="${PROJECT}" \
        --quiet
    restored="$(date -u +%s)"
    remember "${state}" RESTORED "${restored}"

    address="$(private_address "${name}")"
    if [ -z "${address}" ]; then
        error "${name} has no private address."
        exit 1
    fi

    if gcloud run jobs execute "${ADMIN_JOB}" \
        --project="${PROJECT}" \
        --region="${REGION}" \
        --update-env-vars="^|^ADMIN_ACTION=restore-check|RESTORE_DB_HOST=${address}" \
        --wait; then
        remember "${state}" CHECK "passed"
    else
        remember "${state}" CHECK "failed"
    fi
    checked="$(date -u +%s)"
    remember "${state}" CHECKED "${checked}"

    log "Restore took $((restored - started)) seconds; the check finished $((checked - started)) seconds after starting."

    if [ "$(recall "${state}" CHECK)" != "passed" ]; then
        error "The restore check failed. Its yes or no lines are in the admin job's logs."
        exit 1
    fi
}

# True while the instance still exists.
copy_exists() {
    local name="$1"

    gcloud sql instances describe "${name}" \
        --project="${PROJECT}" --format="value(name)" >/dev/null 2>&1
}

# Names every instance still carrying the restore test's label.
labelled_copies() {
    gcloud sql instances list \
        --project="${PROJECT}" \
        --filter="labels.${COPY_LABEL}" \
        --format="value(name)"
}

teardown() {
    local state="$1"
    local name
    local left

    name="$(recall "${state}" COPY)"

    if [ -n "${name}" ]; then
        require_copy_name "${name}"
        if copy_exists "${name}"; then
            gcloud sql instances delete "${name}" --project="${PROJECT}" --quiet
        fi
        if copy_exists "${name}"; then
            error "${name} still exists after it was deleted."
            exit 1
        fi
        remember "${state}" DELETED "${name}"
        log "${name} is gone."
    fi

    left="$(labelled_copies)"
    if [ -n "${left}" ]; then
        error "Instances labelled ${COPY_LABEL} remain: ${left}"
        exit 1
    fi
    remember "${state}" NONE_LEFT "yes"

    log "No restore test instance is left."
}

# Prints a number of seconds as whole minutes, rounded up, or "not
# reached" when the step never finished.
as_minutes() {
    local seconds="$1"

    if [ -z "${seconds}" ]; then
        echo "not reached"
        return 0
    fi

    echo "$(((seconds + 59) / 60)) minutes"
}

# Prints "yes" when a stored value is the one wanted, and "no" otherwise.
yes_if() {
    local value="$1"
    local wanted="$2"

    if [ "${value}" = "${wanted}" ]; then
        echo "yes"
        return 0
    fi

    echo "no"
}

record() {
    local state="$1"
    local summary="$2"
    local run_link="$3"
    local started
    local restored
    local checked
    local restore_seconds=""
    local recovery_seconds=""
    local within="no"

    started="$(recall "${state}" STARTED)"
    restored="$(recall "${state}" RESTORED)"
    checked="$(recall "${state}" CHECKED)"

    if [ -n "${started}" ] && [ -n "${restored}" ]; then
        restore_seconds=$((restored - started))
    fi
    if [ -n "${started}" ] && [ -n "${checked}" ]; then
        recovery_seconds=$((checked - started))
    fi
    if [ -n "${recovery_seconds}" ] && [ "${recovery_seconds}" -le "${TARGET_SECONDS}" ]; then
        within="yes"
    fi

    {
        echo "# Backup restore test, $(date -u +"%-d %B %Y")"
        echo
        echo "- **Run** - ${run_link}"
        echo "- **Backup used** - $(recall "${state}" BACKUP_ID), taken $(recall "${state}" BACKUP_TAKEN)"
        echo "- **Restore time** - $(as_minutes "${restore_seconds}")"
        echo "- **Recovery time, to the check passing** - $(as_minutes "${recovery_seconds}")"
        echo "- **Within the one week target** - ${within}"
        echo "- **The test account was refused on the live database** - $(yes_if "$(recall "${state}" PROBE)" refused)"
        echo "- **The restored copy passed every check** - $(yes_if "$(recall "${state}" CHECK)" passed)"
        echo "- **A deleted file came back from its versions** - $(yes_if "$(recall "${state}" FILES)" passed)"
        echo "- **Copy deleted** - $(recall "${state}" DELETED)"
        echo "- **No restore test instance left** - $(yes_if "$(recall "${state}" NONE_LEFT)" yes)"
    } >> "${summary}"
}

main() {
    local step="${1:-}"
    local state="${2:-}"
    local run_id="${3:-}"
    local run_link="${4:-}"

    if [ -z "${step}" ] || [ -z "${state}" ]; then
        error "Usage: restore-test.sh <probe|restore|files|teardown> <state file> [<run id>]"
        exit 2
    fi

    case "${step}" in
        probe) probe "${state}" ;;
        files)
            if [ -z "${run_id}" ]; then
                error "No run id given. Usage: restore-test.sh files <state file> <run id>"
                exit 2
            fi
            files "${state}" "${run_id}" "$(dirname "${state}")"
            ;;
        record)
            # For record, the third argument is the summary file.
            if [ -z "${run_id}" ] || [ -z "${run_link}" ]; then
                error "Usage: restore-test.sh record <state file> <summary file> <run link>"
                exit 2
            fi
            record "${state}" "${run_id}" "${run_link}"
            ;;
        restore)
            if [ -z "${run_id}" ]; then
                error "No run id given. Usage: restore-test.sh restore <state file> <run id>"
                exit 2
            fi
            restore "${state}" "${run_id}"
            ;;
        teardown) teardown "${state}" ;;
        *)
            error "Unknown step '${step}'. Use probe, restore, files, teardown or record."
            exit 2
            ;;
    esac
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi
