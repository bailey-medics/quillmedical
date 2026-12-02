#!/usr/bin/env bats
# Tests for check-tls-versions.sh, the check after each Terraform apply that
# the live site refuses TLS 1.0 and 1.1 and accepts TLS 1.2 and 1.3.
#
# The handshake is stubbed, so no test reaches the network. The stub
# succeeds for the versions named in ACCEPTS, and records each call.

# shellcheck disable=SC2329

setup() {
    source "${BATS_TEST_DIRNAME}/check-tls-versions.sh"
    CALLS="${BATS_TEST_TMPDIR}/handshakes"
    ACCEPTS="tls1_2 tls1_3"

    # The real handshake, kept under another name before the stub replaces
    # it, for the one test that checks what it asks openssl for.
    eval "real_$(declare -f handshake)"

    handshake() {
        local host="$1"
        local version="$2"

        echo "${host} ${version}" >> "${CALLS}"
        [[ " ${ACCEPTS} " == *" ${version} "* ]]
    }

    # Waiting between attempts is recorded, never slept.
    PAUSES="${BATS_TEST_TMPDIR}/pauses"
    pause() {
        local seconds="$1"

        echo "${seconds}" >> "${PAUSES}"
    }
}

@test "waits for a new policy to reach the load balancer, then passes" {
    handshake() {
        local host="$1"
        local version="$2"
        local tries

        echo "${host} ${version}" >> "${CALLS}"
        tries="$(grep -c "tls1$" "${CALLS}")"
        if [ "${tries}" -le 2 ]; then
            [[ " tls1 tls1_1 tls1_2 tls1_3 " == *" ${version} "* ]]
            return
        fi
        [[ " tls1_2 tls1_3 " == *" ${version} "* ]]
    }

    run main app.example.com

    [ "$status" -eq 0 ]
    [ "$(wc -l < "${PAUSES}")" -eq 2 ]
    [[ "$output" == *"app.example.com accepts TLS 1.2 and 1.3 only."* ]]
}

@test "gives up after the last attempt, naming what was still wrong" {
    ACCEPTS="tls1 tls1_2 tls1_3"
    TLS_CHECK_ATTEMPTS=3

    run main app.example.com

    [ "$status" -eq 1 ]
    [ "$(wc -l < "${PAUSES}")" -eq 2 ]
    [ "$(grep -c "tls1$" "${CALLS}")" -eq 3 ]
    [[ "$output" == *"accepted TLS 1.0"* ]]
}

@test "does not wait when the first attempt passes" {
    run main app.example.com

    [ "$status" -eq 0 ]
    [ ! -e "${PAUSES}" ]
}

@test "passes when only TLS 1.2 and 1.3 are accepted" {
    run main app.example.com

    [ "$status" -eq 0 ]
    [[ "$output" == *"app.example.com accepts TLS 1.2 and 1.3 only."* ]]
}

@test "tries every version on every host" {
    run main app.example.com example.com

    [ "$status" -eq 0 ]
    [ "$(wc -l < "${CALLS}")" -eq 8 ]
    grep -qx "example.com tls1" "${CALLS}"
    grep -qx "example.com tls1_1" "${CALLS}"
    grep -qx "app.example.com tls1_2" "${CALLS}"
    grep -qx "app.example.com tls1_3" "${CALLS}"
}

@test "fails when TLS 1.1 is accepted, naming it" {
    ACCEPTS="tls1_1 tls1_2 tls1_3"

    run main app.example.com

    [ "$status" -eq 1 ]
    [[ "$output" == *"app.example.com accepted TLS 1.1, which it should refuse."* ]]
}

@test "fails when TLS 1.0 is accepted, naming it as 1.0" {
    ACCEPTS="tls1 tls1_2 tls1_3"

    run main app.example.com

    [ "$status" -eq 1 ]
    [[ "$output" == *"accepted TLS 1.0"* ]]
}

@test "fails when TLS 1.2 is refused" {
    ACCEPTS="tls1_3"

    run main app.example.com

    [ "$status" -eq 1 ]
    [[ "$output" == *"app.example.com refused TLS 1.2, which it should accept."* ]]
}

@test "an unreachable host fails, rather than passing as refusing old versions" {
    ACCEPTS=""

    run main app.example.com

    [ "$status" -eq 1 ]
    [[ "$output" == *"refused TLS 1.2"* ]]
    [[ "$output" == *"refused TLS 1.3"* ]]
}

@test "one bad host fails the run, and the good one is still reported" {
    handshake() {
        local host="$1"
        local version="$2"

        if [ "${host}" = "old.example.com" ]; then
            return 0
        fi
        [[ " tls1_2 tls1_3 " == *" ${version} "* ]]
    }

    run main app.example.com old.example.com

    [ "$status" -eq 1 ]
    [[ "$output" == *"app.example.com accepts TLS 1.2 and 1.3 only."* ]]
    [[ "$output" == *"old.example.com accepted TLS 1.1"* ]]
}

@test "no host is refused as wrong usage" {
    run main

    [ "$status" -eq 2 ]
    [[ "$output" == *"No host given"* ]]
}

@test "openssl lowers its own security level, so an old version is really tried" {
    local bin="${BATS_TEST_TMPDIR}/bin"

    mkdir -p "${bin}"
    cat > "${bin}/timeout" <<'EOF'
#!/usr/bin/env bash
shift
"$@"
EOF
    cat > "${bin}/openssl" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$@" > "${BATS_TEST_TMPDIR}/openssl-args"
EOF
    chmod +x "${bin}/timeout" "${bin}/openssl"

    PATH="${bin}:${PATH}" run real_handshake app.example.com tls1_1

    [ "$status" -eq 0 ]
    grep -qx -- "-tls1_1" "${BATS_TEST_TMPDIR}/openssl-args"
    grep -qx -- "DEFAULT:@SECLEVEL=0" "${BATS_TEST_TMPDIR}/openssl-args"
    grep -qx -- "app.example.com:443" "${BATS_TEST_TMPDIR}/openssl-args"
    grep -qx -- "-servername" "${BATS_TEST_TMPDIR}/openssl-args"
}
