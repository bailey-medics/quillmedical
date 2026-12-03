# Yearly backup restore test plan

Nobody has ever restored App production from a backup. The NHS Data Security
and Protection Toolkit asks whether backups "are tested at least annually",
and says the plan to restore "should include which systems need to be
recovered, and in what order". The item is mandatory. Cloud SQL takes the
backups, but a backup that has never been restored is a hope, not a control.
The business continuity target allows App production to be down for up to a
week, and nothing yet shows that a restore fits inside that week.

This plan delivers three things. The first is a written recovery order for a
real disaster. The second is one workflow that restores the newest database
backup into a throwaway copy, checks it without anyone reading personal data,
times it, tears it down with proof, and writes a short result. The third is a
yearly schedule that runs the workflow again, so the evidence renews itself.
Nothing in any phase writes to the live database, and nothing touches a
live object in a bucket.

## Open questions

- [x] **Where does the test restore land: a throwaway instance in the
      same project, or a separate project?** - A throwaway Cloud SQL
      instance in `quill-medical-app`, restored from the newest backup and
      destroyed at the end. Mark chose this on 3 December 2026: "ok a throw
      away db please". A separate project, such as
      `quill-medical-restore`, was considered. It would isolate the copy
      more strongly and rehearse more of a project-level disaster, because
      it proves the backups can be used from outside the project. But its
      project, network and IAM are standing infrastructure, which means
      two or three more Terraform phases. The throwaway instance proves the
      data can be restored, which is what the toolkit item asks, with a
      much smaller build. A separate project can come later, and every
      phase here carries over to it.

- [x] **Should a copy of the database and the passports be kept outside
      `quill-medical-app`?** - Yes, in a later plan of its own. This plan
      records it as a known gap and builds nothing for it. Answered in
      `/g`, 3 December 2026. Today every backup and every object version
      lives inside the one project. Deleting the project (by mistake, or by
      an attacker holding owner rights) would take all of it once Google's
      30 day recovery window closed. The throwaway instance cannot help
      there either, because it restores from backups inside the project. A
      scheduled export to a bucket in another project would close that gap.
      That is a separate plan; this question only asked whether to write it.

- [x] **Where is the yearly result kept as evidence?** - In Mark's
      private company governance records, not in this public repository.
      The docs site would have published it. Phase 5 changes to match.
      Answered in `/g`, 3 December 2026.

- [x] **Which month does the yearly run fall in?** - May, a month before
      the toolkit's 30 June deadline. That leaves time to fix a failure,
      and the evidence is under two months old when submitted. Answered in
      `/g`, 3 December 2026.

- [x] **Which bucket does the file restore test run in?** - The passports
      bucket, `quill-passports-app`, because it is the one a real recovery
      would most need. The test account's rights there are limited by an
      IAM condition to the `restore-test/` folder. Answered in `/g`,
      3 December 2026.

- [x] **What if Cloud SQL's IAM conditions cannot limit the
      `restore-test` account to instances named `quill-restore-test-*`?**
      - `/f` stops at Phase 3 and asks Mark, who then chooses between the
      script's own name check alone and a separate restore project.
      Nothing is built that could reach the live database without the
      limit. Answered in `/g`, 3 December 2026.

## Before running /f

- [x] **Answer the open questions above**, in `/g`. Done, 3 December 2026.

## Phase 1: Set soft delete, and write down the recovery order

- [x] Set `soft_delete_policy` on every bucket Terraform makes, so the
      number of days a deleted file can be brought back is written in the
      code rather than left to Google's default. Mark chose this in `/g`,
      3 December 2026, because the build session cannot read the live
      setting. Seven days (`retention_duration_seconds = 604800`) on
      `modules/cloud-storage`, `modules/passport-storage` (the passports
      bucket), `modules/teaching-video-pipeline` (the processed bucket) and
      `modules/guide-assets`. That matches Google's default for buckets
      made since March 2024, so the apply should change nothing in
      practice; the Terraform plan on the pull request shows whether it
      does. The two buckets whose job is to expire things, the deleted
      passports archive and the video uploads bucket, get
      `retention_duration_seconds = 0`, soft delete off: a test passport
      deleted after its 30 days should then be gone, not held a week
      more. This is applied on merge by `terraform.yml`. The public site
      bucket, `quill-medical-app-landing-uk` in `modules/load-balancer`,
      was found while building and gets 7 days too.

- [x] Write `docs/docs/infrastructure/backup-and-restore.md`, and link it
      from the infrastructure index. It says what is backed up, how, and in
      what order a real recovery brings things back. This is the part of
      the toolkit item that asks "which systems need to be recovered, and in
      what order". The page records what is true today, read from `infra/`:

      - **Core database, `quill-core-app`** - Cloud SQL PostgreSQL in
        `europe-west2`. 30 daily backups at 03:00 UTC, kept in London
        (`backup_configuration.location`), and 7 days of point-in-time
        recovery. `retain_backups_on_delete = true`, so deleting the
        instance keeps the backups. Set in `infra/modules/cloud-sql/main.tf`
        and `infra/main.tf`.

      - **Passports, `quill-passports-app`** - object versioning on, no
        lifecycle rule, so every earlier version of a bundle stays. This
        is the one store with no other source: nothing can rebuild a
        passport. Set in `infra/modules/passport-storage/main.tf`.

      - **Deleted test passports, `quill-passports-deleted-app`** - no
        versioning, everything expires after 30 days by design. Not backed
        up, on purpose.

      - **Teaching images, `quill-teaching-banks-app`** - versioning on,
        old versions removed after a year. The teaching repositories can
        rebuild it: the teaching pipeline uploads it again.

      - **Processed teaching videos, `quill-teaching-videos-processed-app`**
        - versioning on. The transcode job usually deletes the upload it
        worked from, so this bucket is the only copy of each video. It can
        be rebuilt only from wherever the educator kept the original.

      - **Video uploads, `quill-teaching-videos-source-app`** - no
        versioning, short lifecycle. Transient by design.

      - **Guide pictures, the two `quill-medical-app-guide-assets` buckets**
        - no versioning, and the guide screenshot workflow remakes every
        object. Nothing to restore.

      - **Soft delete** - 7 days on every bucket above except the two that
        expire by design, as the first step of this phase sets it. A
        deleted object can be brought back within that week.

      - **Secrets** - Terraform makes every secret's container. The
        database password is generated by Terraform. The values Terraform
        cannot make (such as the Slack webhook and third party keys) are
        listed with where each comes from.

      Then the recovery order, each step with what it needs from the step
      before:

      1. **Project, network and private service connection**, by
         `terraform apply` from `infra/`. Everything else needs them.
      2. **Secrets**, by the same apply, and the hand-set values put back.
      3. **Core database**, restored from the newest good backup, or to a
         point in time within 7 days. The services cannot start without it.
      4. **Passports**, checked for a missing or damaged bundle, and any
         put back from an earlier version. First of the buckets, because
         nothing else can rebuild them.
      5. **Processed teaching videos**, the same way. Second, because the
         original may no longer exist anywhere.
      6. **Teaching images**, by running the teaching pipeline again.
      7. **Cloud Run services and jobs**, by `deploy.yml`, which runs the
         migrations through the admin job.
      8. **Load balancer, certificates and DNS**, by the same apply.
         Certificates can take an hour to issue.
      9. **Scheduled jobs, monitoring and analytics**, last: the service
         works without them.

      For a real restore of the database, the page gives the exact
      commands and says to restore into a new instance and repoint the
      services, never over the live instance while it still holds data
      somebody might need.

## Phase 2: An admin job action that checks a restored copy

- [x] Add a `restore-check` action to `backend/scripts/admin_cli.py`,
      with tests in `backend/tests/admin_cli_test.py`. The admin Cloud Run
      job already runs inside the VPC and can reach a private address, so
      the check runs there. No person and no laptop connects to the copy.

      The action reads two connection settings: the live database it
      already uses (`CORE_DB_HOST`), and the copy, from a new
      `RESTORE_DB_HOST`. The copy accepts the same user and password,
      because a restored instance carries the users of the backup. It
      refuses to start unless `RESTORE_DB_HOST` is set and differs from
      `CORE_DB_HOST`. It never writes to either database: every statement
      is a `SELECT`, and it opens both connections read only
      (`SET default_transaction_read_only = on`).

      The checks, each printed as a name and yes or no:

      - **The copy answers** - a connection opens and `SELECT 1` returns.
      - **The migration head matches** - `alembic_version` on the copy
        equals the live one. A migration that ran since the backup was
        taken would make them differ, so a mismatch where the copy's head
        is the live head's direct parent also passes, and says so.
      - **Every table is there** - the set of tables in the `public`
        schema is the same on both.
      - **No table came back empty** - every table with rows in the live
        database has rows in the copy.
      - **The counts are close** - each table's row count on the copy is
        within a set margin of the live count (a day's change, at most 5%
        or 50 rows, whichever is larger). The counts themselves are never
        printed: the deploy and restore logs of a public repository are
        public, and a count of users is business information.
      - **Foreign keys hold** - for each foreign key, a count of rows on
        the copy whose reference points nowhere is zero.
      - **Constraints are valid** - no constraint on the copy has
        `convalidated = false`.

      Exit code 0 when every check passes, 1 otherwise. The output holds
      check names and yes or no only, and a total such as "7 of 7 checks
      passed". Tests cover each check failing on its own, the refusal when
      the two hosts are the same, and that no count appears in the output.
      Built as `backend/app/restore_check.py`, with its tests beside it in
      `restore_check_test.py`, and the action's guards tested in
      `backend/tests/admin_cli_test.py`. The constraint check reads
      `pg_constraint`, so it only runs against PostgreSQL; the SQLite
      tests cover it through `compare()` instead.

## Phase 3: A restore-test identity, in Terraform

- [x] Add a service account `restore-test` in `infra/runtime-identities.tf`,
      reached from GitHub Actions through the existing Workload Identity
      Federation pool, and only from a new GitHub environment named
      `restore-test` with Mark as its required reviewer. This identity is
      standing infrastructure, so it is made in Terraform, as Quill's rule
      on infrastructure changes requires. The service account goes in
      `infra/`, applied on merge. The `restore-test` environment goes in
      `infra/github/environments.tf`, beside the `app` environment, and is
      applied by hand with `just terraform-github` after this phase merges,
      as every change to `infra/github` is. The workflow in Phase 4 cannot
      run until it has been applied.

      It holds the least it needs:

      - **Make and delete instances, but only test ones** -
        `roles/cloudsql.admin`, with an IAM condition limiting it to
        instances whose name starts `quill-restore-test-`. The live
        instance is outside the condition, so this account cannot restore
        over it, change it or delete it, whatever the workflow does.
      - **Read the live instance's backups** - `roles/cloudsql.viewer`,
        which lists backups and reads them, and changes nothing.
      - **Run the admin job with one override** -
        `roles/run.developer` on the admin job alone, so it can execute it
        with `RESTORE_DB_HOST` set.

      The test that the guard holds runs in Phase 4's workflow, before
      anything is restored: as `restore-test`, it asks for an on-demand
      backup of `quill-core-app`, which needs admin rights on that
      instance. The request must be refused. If it is allowed, the
      condition is not working: the run stops and posts to Slack, and the
      only effect is one extra on-demand backup, which harms nothing.
      Google's documentation could not be read from the build session to
      confirm the condition covers every permission, so this probe is what
      proves it, and a wrong guess fails closed.

      If Cloud SQL's IAM conditions cannot express the name limit, Phase 3
      stops and asks Mark, because the script's own name check would then
      be the only guard between this account and the live instance.
      Built as `infra/restore-test.tf`. The account is bound to the
      subject GitHub gives a job in the `restore-test` environment,
      `repo:bailey-medics/quillmedical:environment:restore-test`, rather
      than to the whole repository, so no other workflow can act as it.
      It also holds `roles/compute.networkViewer`, to put the copy on the
      private network, and `roles/run.viewer` on the admin job, to wait
      for the check to finish.

      After this phase merges, Mark:

      1. Runs `just terraform-github`, which makes the `restore-test`
         environment.
      2. Runs `gh secret set GCP_WIF_PROVIDER --env restore-test`, with
         the same value the `app` environment holds.

## Phase 4: The restore workflow

- [x] Add `.github/workflows/restore-test.yml`, started by hand
      (`workflow_dispatch`), running in the `restore-test` environment, so
      Mark approves each run. Its steps live in a script,
      `.github/scripts/restore-test/restore-test.sh`, with bats tests
      beside it, as the other workflow scripts are.

      The script:

      1. **Names the copy** `quill-restore-test-<date>-<run id>`, and
         refuses any name without the `quill-restore-test-` prefix. A
         second guard beside the IAM condition.
      2. **Finds the newest successful backup** of `quill-core-app`, and
         records its id and the time it was taken.
      3. **Makes the copy**: same tier and PostgreSQL version as the live
         instance, `europe-west2`, private address on the existing
         network, no public address, backups off, deletion protection off,
         and a label `purpose=restore-test`. It notes the time.
      4. **Restores the backup into the copy** and waits for it to finish.
         It notes the time again. The restore time is the gap between
         these two notes, and the time from step 3 to the end of step 5 is
         the full recovery time recorded.
      5. **Runs the admin job's `restore-check`** with the copy's private
         address, and keeps its yes or no output.
      6. **Deletes the copy**, in a step that runs whether the earlier
         steps passed or failed, so a failed run never leaves real data
         sitting in a spare instance.
      7. **Proves it is gone**: `gcloud sql instances describe` on the
         copy's name must answer "not found", and the list of instances
         labelled `purpose=restore-test` must be empty. Either failing
         fails the run and posts to Slack.

      Who can reach the copy while it lives: the `restore-test` account,
      the admin job's account, and the project's owners. It has no public
      address, it sits in London, and it is gone within the run.

      Why this is not a breach of "infrastructure changes go through
      Terraform": that rule exists so that standing infrastructure is
      reviewed, recorded and can be rebuilt. The copy is not standing: it
      lives for one run, is made and destroyed by reviewed code in this
      repository, and the workflow file is its record. Making it in
      Terraform would mean an apply to create it and another to remove it,
      with real personal data in a resource the state file then tracks.
      The identity that may make it is standing, and that is in Terraform
      (Phase 3).

      Why it runs from GitHub Actions rather than the dev box: the dev box
      has no route into App production's private network and holds no
      production credentials, and it should stay that way. An Actions run
      also leaves its own log, which is part of the evidence.
      Built as planned, with three additions found while building:

      - **The probe runs first**, as Phase 3 describes: the script's
        `probe` step asks for an on-demand backup of `quill-core-app` and
        fails the run if the request is allowed.
      - **The check's per-line output stays in the admin job's logs.** The
        workflow learns pass or fail from the job execution's exit code.
        Reading the lines back would mean giving `restore-test` the right
        to read the project's logs, which hold far more than this check.
      - **The run id is passed to the script as an argument**, so the
        script relies on nothing it happens to inherit.

## Phase 5: Test a file restore, record the result, and repeat each year

- [x] Add a file restore check to the same script. It never touches a real
      passport. It writes a small canary object, `restore-test/canary-<run
      id>`, into `quill-passports-app` (the bucket that matters most and is
      versioned), overwrites it, deletes it, brings back the first version
      from the noncurrent versions, and checks its hash matches. Then it
      removes the canary and all its versions. This proves that versioning
      can bring a lost or overwritten file back, which is how a passport
      would be recovered. The `restore-test` account gets
      `roles/storage.objectAdmin` on that bucket with an IAM condition
      limiting it to the `restore-test/` prefix, added to Phase 3's
      Terraform in this phase.

- [x] Write the result. The script prints a short markdown record to the
      run's job summary. The record is kept in Mark's private company
      governance records, not in this repository, as Mark chose in `/g`.
      After each run, a Claude session on the dev box reads the summary
      with `gh run view` and commits it there. No token for the private
      repository is ever stored in this public one. Because the job
      summary of a public repository is public, the record holds nothing
      that the public may not read. It holds:

      - the date, and the run's link;
      - the backup used: its id and when it was taken;
      - the restore time, and the full recovery time, against the one week
        target;
      - each check, yes or no;
      - the file restore check, yes or no;
      - what was torn down, and the proof it is gone.

      It names no user and gives no count. The script's bats tests check
      that the record has every field and nothing that looks like an email
      address.

- [x] Add a yearly `schedule` to the workflow, in May, a month before
      the toolkit's 30 June deadline. A scheduled run still waits for Mark's approval in
      the `restore-test` environment, so it reminds rather than runs alone.
      Add a line to `docs/docs/infrastructure/backup-and-restore.md` from
      Phase 1 saying the yearly test exists, when it runs, and that its
      records are kept privately, without naming where.
      Built as planned. The schedule is `0 8 1 5 *`, 1 May at 08:00 UTC.
      The canary is checked by generation number rather than by listing
      the bucket, because the IAM condition limits the account to objects
      under `restore-test/`, and listing is a permission on the whole
      bucket.

## Decisions

- **The checks compare the copy with live production, not with a stored
  snapshot.** A stored snapshot of counts would itself be data to protect
  and keep up to date. Comparing with the live database within a margin
  needs nothing stored, and the margin covers the day since the backup.

- **The restore is checked by the admin job, not by a person.** The copy
  holds real users' data. Running the checks inside the job that already
  reaches the private network means nobody signs in to the copy, and only
  yes or no leaves it.
