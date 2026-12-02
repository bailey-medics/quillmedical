#!/usr/bin/env bash
# Starts Owl's Claude Code session in tmux, unless one is
# already running.
#
# Usage: start-session.sh
#
# Run by quill-owl.service before the daemon starts. A session
# that is already there is left alone, so one a person is sitting in
# survives a restart of the daemon.
#
# The session is owl, the name `just cc` (mark-house-style's
# scripts/tmux/claude-session.sh) gives Owl's
# worktree, quillmedical-owl, so `acc` attaches to it as to any other
# worktree. While this service is enabled, that script refuses to
# start a plain Claude there: one started that way would lack the
# environment and the flags below, and this script would find it and
# leave it alone.
#
# The session runs `claude` in quillmedical-owl with QUILL_OWL=true,
# which is what turns on the busy-flag hook and the standing permission in
# CLAUDE.md, and nothing else sets it. It may read the alert files the
# daemon writes, and runs without a prompt only the commands
# the /alert skill needs beyond reading and testing (--allowedTools): a
# prompt would stall a run with nobody there to answer it. When `claude`
# exits, a login shell takes its place, so the tmux session stays for a
# person to start it again. Remote Control is on from the start, under the
# worktree's name, as reboot-config does for the others.
#
# The session must never stop to ask anything, because the watcher types
# into the pane blind: on 4 November 2026 two alerts were typed into an
# open dialog and lost. So it runs in auto mode, given explicitly because
# `defaultMode: auto` in the project settings does not take effect from a
# project file, which decides each tool call rather than prompting. The
# ways auto mode still asks are closed: AskUserQuestion is refused, so a
# run writes its assumption in the thread instead; reads outside the
# working directories are refused rather than asked about, through
# session-settings.json; and the feedback survey is off. That file also
# switches off the tips and suggestions drawn in the pane, so what the
# watcher reads there is the prompt and nothing else. It is passed with
# --settings, so it applies to this session and no other worktree.
#
# The alerts folder is added through that file's
# permissions.additionalDirectories, never --add-dir. Claude Code asks
# whether to trust a folder given with --add-dir, at every start, so Owl
# sat at that question after each restart and missed alerts. A folder
# listed in a --settings file is added without asking. The file names the
# folder as ~/.local/state/quill-owl/alerts, so the state folder must be
# there: one moved by OWL_STATE or XDG_STATE_HOME is refused, because the
# watcher would write alerts where Claude cannot read them.
#
# CLOUDSDK_CONFIG gives the session gcloud settings of its own, holding the
# log reader's key and nothing else. The watcher runs as the same user as
# everything else on the box, so the key activated in the ordinary place
# would become the account for every gcloud command there, and a later
# `gcloud auth login` would quietly take it back.
#
# The tmux server is started as a transient systemd service of its own,
# tmux-server.service, never in this service's process group. Whichever
# `tmux new-session` runs first starts the server, and at boot that is this
# script, run by quill-owl.service. A server started in the
# service's group is killed with it, so a restart of the watcher once closed
# every session on the box, q1 to q6, and every Claude in them.
#
# It is a service rather than a scope because a scope runs its command in
# this process, so the server inherited this service's NoNewPrivileges, and
# nobody could sudo in any tmux pane on the box. The user manager spawns a
# transient service itself, so the server inherits nothing from Owl.
#
# OWL_TMUX_TARGET, OWL_WORKTREE and
# OWL_STATE change the session name, the worktree and the
# state folder, as they do for the daemon. The state folder is checked
# against the one session-settings.json names, as above.
set -euo pipefail

# Pushing and opening pull requests go through the stack recipes only, as
# everywhere else in the repository: `just stack-submit` pushes the stack and
# opens its pull requests, so neither a bare `git push` nor `gh pr create` is
# here, and the /alert skill refuses both.
#
# Owl's own journal and service state are allowed too, so a question to
# Owl about whether it is working is answered without a prompt.
#
# The web and the GitHub API are read through fetch.sh and gh-get.sh, never
# a bare curl or gh api, which would take any flag after an allowed pattern,
# including ones that send data. The Bash guard refuses both.
#
# The logs are read through read-logs.sh, never a bare `gcloud logging
# read`, which would hand the session user ids, IP addresses and emails.
# The Bash guard refuses that too.
#
# `printenv QUILL_OWL` is how the /alert skill learns it may open a pull
# request. It is allowed exactly, with no `:*`, so it reads that one
# variable and no other; auto mode asks about `echo "$QUILL_OWL"`, because
# an expanded variable might hold a secret.
readonly ALLOWED_TOOLS=(
    "Bash(printenv QUILL_OWL)"
    "Bash(scripts/owl/fetch.sh:*)"
    "Bash(scripts/owl/gh-get.sh:*)"
    "Bash(just stack-fresh:*)"
    "Bash(just stack-new:*)"
    "Bash(just stack-submit:*)"
    "Bash(just stu:*)"
    "Bash(gh pr edit:*)"
    "Bash(gh pr ready:*)"
    "Bash(scripts/owl/read-logs.sh:*)"
    "Bash(scripts/slack-reply.sh:*)"
    "Bash(journalctl --user -u quill-owl:*)"
    "Bash(systemctl --user is-active quill-owl:*)"
    "Bash(systemctl --user status quill-owl:*)"
)

# The service the tmux server runs in, so `systemctl --user status
# tmux-server.service` finds it.
readonly TMUX_UNIT="tmux-server"

# How many fifths of a second to wait for another starter's server.
readonly TMUX_WAIT_TRIES="${TMUX_WAIT_TRIES:-25}"

# Runs a tmux command that may start the server, in a service of its own.
#
# A server already running only needs asking for a session, so tmux runs as
# it is. Without systemd-run, as in the tests' container, it runs as it is
# too.
#
# With no server, the command starts one in the service, which lasts as long
# as the server: Type=forking because the tmux client starts the server and
# exits, and systemd then takes the server as the service's main process. The
# server is outside this service, and the user manager, not this process,
# started it. --collect lets a failed service go, so it never holds the name.
#
# At boot, other scripts on the box start tmux sessions at the same moment as
# this, and systemd refuses a unit name already in use. The starter that
# loses waits for the winner's server, then asks it.
start_tmux() {
    if ! command -v systemd-run >/dev/null 2>&1 || tmux list-sessions >/dev/null 2>&1; then
        tmux "$@"
        return
    fi

    if systemd-run --user --quiet --collect --unit="${TMUX_UNIT}" \
        --property=Type=forking tmux "$@"; then
        return
    fi

    local try
    for ((try = 0; try < TMUX_WAIT_TRIES; try++)); do
        sleep 0.2
        if tmux list-sessions >/dev/null 2>&1; then
            tmux "$@"
            return
        fi
    done

    echo "✗ No tmux server came up, in ${TMUX_UNIT}.service or out of it." >&2
    return 1
}

main() {
    local session="${OWL_TMUX_TARGET:-owl}"
    local worktree="${OWL_WORKTREE:-${HOME}/github/quillmedical-owl}"
    local state="${OWL_STATE:-${XDG_STATE_HOME:-${HOME}/.local/state}/quill-owl}"
    local gcloud_config="${HOME}/.config/quill-owl/gcloud"
    local settings
    settings="$(cd -- "${BASH_SOURCE[0]%/*}" && pwd)/session-settings.json"

    # `=` asks for that exact name, so a session called owl2 does not
    # count as this one.
    if tmux has-session -t "=${session}" 2>/dev/null; then
        echo "The tmux session ${session} is already running; left as it is."
        return 0
    fi

    if [ ! -d "${worktree}" ]; then
        echo "✗ No worktree at ${worktree}." >&2
        return 1
    fi

    if [ "${state}" != "${HOME}/.local/state/quill-owl" ]; then
        echo "✗ Owl's state folder is ${state}, but session-settings.json lets Claude read alerts in ~/.local/state/quill-owl only. Unset OWL_STATE and XDG_STATE_HOME." >&2
        return 1
    fi

    mkdir -p "${state}/alerts"
    chmod 0700 "${state}" "${state}/alerts"

    local command
    command="export QUILL_OWL=true CLOUDSDK_CONFIG=$(printf '%q' "${gcloud_config}") CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY=1; claude"
    command+=" --remote-control $(printf '%q' "$(basename "${worktree}")")"
    command+=" --permission-mode auto"
    command+=" --settings $(printf '%q' "${settings}")"
    command+=" --disallowedTools AskUserQuestion"
    command+=" --allowedTools $(printf '%q ' "${ALLOWED_TOOLS[@]}")"
    command+="; exec bash -l"

    start_tmux new-session -d -s "${session}" -c "${worktree}" bash -lc "${command}"
    echo "Started the tmux session ${session} in ${worktree}."
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi
