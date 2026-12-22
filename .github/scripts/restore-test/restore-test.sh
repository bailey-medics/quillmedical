#!/usr/bin/env bash
# Restores the newest backup of the core database into a throwaway
# instance, checks it with the admin job, and deletes it.
#
# Usage: restore-test.sh <step> <state file> [<run id>]
#
#   probe     Fails unless this account is refused admin rights on the
#             live instance. Run first: it proves the IAM condition in
#             infra/restore-test.tf holds before anything is restored.
#   restore   Makes the copy, restores the newest backup into it, and
#             runs the admin job's restore-check against it. Needs the
#             run id, which goes in the copy's name.
#   teardown  Deletes the copy, and fails unless it is gone. Run it
#             whether the steps before it passed or failed.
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
    if gcloud sql backups create --instance="${LIVE_INSTANCE}" \
        --project="${PROJECT}" --async --quiet >/dev/null 2>&1; then
        error "This account could start a backup of ${LIVE_INSTANCE}, so the IAM condition is not holding. Nothing was restored."
        exit 1
    fi

    log "Refused admin rights on ${LIVE_INSTANCE}, as it should be."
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

main() {
    local step="${1:-}"
    local state="${2:-}"
    local run_id="${3:-}"

    if [ -z "${step}" ] || [ -z "${state}" ]; then
        error "Usage: restore-test.sh <probe|restore|teardown> <state file> [<run id>]"
        exit 2
    fi

    case "${step}" in
        probe) probe ;;
        restore)
            if [ -z "${run_id}" ]; then
                error "No run id given. Usage: restore-test.sh restore <state file> <run id>"
                exit 2
            fi
            restore "${state}" "${run_id}"
            ;;
        teardown) teardown "${state}" ;;
        *)
            error "Unknown step '${step}'. Use probe, restore or teardown."
            exit 2
            ;;
    esac
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi
