#!/usr/bin/env bash
# Fails unless each host refuses TLS 1.0 and 1.1 and accepts TLS 1.2 and 1.3.
#
# Usage: check-tls-versions.sh <host> [<host> ...]
#
# The load balancer's SSL policy, in infra/modules/load-balancer/main.tf,
# sets TLS 1.2 as the oldest version. Terraform applies it, so this runs
# after the apply, against the live site, to show it took and to catch it
# slipping back.
#
# Each version is tried with openssl s_client, with the client's own
# security level lowered to 0. OpenSSL 3 refuses TLS 1.0 and 1.1 itself at
# its default level, so without that a refusal would say nothing about the
# server. curl refuses them the same way, which is why this does not use it.
#
# A new or changed policy takes some minutes to reach every Google front
# end, so a check straight after the apply can still see the old versions
# accepted. It tries again every TLS_CHECK_INTERVAL_SECONDS (default 30),
# up to TLS_CHECK_ATTEMPTS times (default 20), before failing.
#
# Safe to run any number of times: it only opens connections.
#
# Exits 0 when every host behaves; exits 1 and names each version that
# still answered wrongly on the last attempt otherwise. A host that cannot
# be reached at all fails, because it then accepts neither TLS 1.2 nor 1.3.
set -euo pipefail

# shellcheck source=../shared/logging.sh
source "$(dirname "${BASH_SOURCE[0]}")/../shared/logging.sh" "check-tls-versions"

readonly REFUSED_VERSIONS=("tls1" "tls1_1")
readonly ACCEPTED_VERSIONS=("tls1_2" "tls1_3")

# Succeeds when the host completes a handshake on one TLS version.
# Isolated so tests can stub it.
handshake() {
    local host="$1"
    local version="$2"

    timeout 20 openssl s_client \
        -connect "${host}:443" \
        -servername "${host}" \
        "-${version}" \
        -cipher "DEFAULT:@SECLEVEL=0" \
        </dev/null >/dev/null 2>&1
}

# Waits between attempts. Isolated so tests can stub it.
pause() {
    local seconds="$1"

    sleep "${seconds}"
}

# Prints a version as people write it: tls1_1 as "TLS 1.1".
version_name() {
    local version="$1"
    local number

    number="${version#tls}"
    number="${number/_/.}"
    if [ "${number}" = "1" ]; then
        number="1.0"
    fi

    echo "TLS ${number}"
}

# Checks one host, printing each wrong answer. Returns 1 if there was any.
check_host() {
    local host="$1"
    local version
    local wrong=0

    for version in "${REFUSED_VERSIONS[@]}"; do
        if handshake "${host}" "${version}"; then
            error "${host} accepted $(version_name "${version}"), which it should refuse."
            wrong=1
        fi
    done

    for version in "${ACCEPTED_VERSIONS[@]}"; do
        if ! handshake "${host}" "${version}"; then
            error "${host} refused $(version_name "${version}"), which it should accept."
            wrong=1
        fi
    done

    if [ "${wrong}" -eq 0 ]; then
        log "${host} accepts TLS 1.2 and 1.3 only."
    fi

    return "${wrong}"
}

# Checks every host once. Returns 1 if any answered wrongly.
check_hosts() {
    local host
    local failed=0

    for host in "$@"; do
        check_host "${host}" || failed=1
    done

    return "${failed}"
}

main() {
    local attempts="${TLS_CHECK_ATTEMPTS:-20}"
    local interval="${TLS_CHECK_INTERVAL_SECONDS:-30}"
    local attempt=1

    if [ "$#" -eq 0 ]; then
        error "No host given. Usage: check-tls-versions.sh <host> [<host> ...]"
        exit 2
    fi

    until check_hosts "$@"; do
        if [ "${attempt}" -ge "${attempts}" ]; then
            error "Still wrong after ${attempts} attempts."
            exit 1
        fi

        log "Attempt ${attempt} of ${attempts} wrong. A new policy can take minutes to spread; trying again in ${interval} seconds."
        pause "${interval}"
        attempt=$((attempt + 1))
    done

    exit 0
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi
