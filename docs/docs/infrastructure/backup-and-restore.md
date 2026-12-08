# Backup and restore

What App production keeps copies of, how long it keeps them, and the order
to bring things back after a disaster. The settings are all in `infra/`, and
this page says where.

## What is backed up

- **Core database, `quill-core-app`** - Cloud SQL PostgreSQL in London
  (`europe-west2`). It takes a backup every day at 03:00 UTC and keeps the
  last 30. The backups are kept in London too, set by
  `backup_configuration.location`. Point-in-time recovery reaches back 7
  days, so the database can be put back to any minute in that week.
  `retain_backups_on_delete = true`, so deleting the instance keeps its
  backups. Set in `infra/modules/cloud-sql/main.tf` and `infra/main.tf`.

- **Passports, `quill-passports-app`** - object versioning is on, and the
  bucket has no lifecycle rule, so every earlier version of a passport
  bundle stays. This is the one store nothing else can rebuild. Set in
  `infra/modules/passport-storage/main.tf`.

- **Deleted test passports, `quill-passports-deleted-app`** - no
  versioning, and everything in it expires after 30 days. Not backed up,
  on purpose: it exists so a deletion can be undone within a month, and
  then forgotten.

- **Teaching images, `quill-teaching-banks-app`** - versioning is on, and
  versions older than a year are removed. The teaching pipeline can upload
  everything again from the teaching repositories.

- **Processed teaching videos, `quill-teaching-videos-processed-app`** -
  versioning is on. The transcode job usually deletes the upload it worked
  from, so this bucket holds the only copy of each video. It can be rebuilt
  only from the educator's own original.

- **Video uploads, `quill-teaching-videos-source-app`** - no versioning,
  and uploads expire quickly. They are transient by design.

- **Guide pictures, `quill-medical-app-guide-assets` and
  `quill-medical-app-guide-assets-private`** - no versioning. The guide
  screenshot workflow remakes every picture, so there is nothing to
  restore.

- **Public site, `quill-medical-app-landing-uk`** - the public site
  workflow rebuilds it from this repository.

- **Soft delete** - a deleted object can be brought back for 7 days, in
  every bucket above except two. The deleted passports archive and the
  video uploads bucket have soft delete off, because expiring is their
  job. Each bucket's `soft_delete_policy` sets this.

- **Secrets** - Terraform makes every secret in Secret Manager, in
  `module "secrets"` in `infra/main.tf`. It also writes the values of
  `core-db-password`, `jwt-secret` and `vapid-private`. The other values
  were put in by hand, and the comments beside each name say where each
  comes from: the Amazon SES keys, the PagerDuty key, the SMS number, the
  feedback email addresses, the feedback Slack webhook and the video
  signing key.

## The yearly restore test

The `Restore test` workflow, `.github/workflows/restore-test.yml`, tests
the backups once a year, on 1 May, and can be run by hand at any time.
Every run waits for approval in the `restore-test` environment. It
restores the newest database backup into a throwaway instance, checks it
with `restore-check`, brings back a deleted canary file in the passports
bucket, deletes the copy and proves it is gone. Each run writes a short
record to its job summary, which is kept in Quill Medical's private
company records as evidence.

## The order of recovery

After losing the project, or most of it, bring things back in this order.
Each step needs the ones above it.

1. **Project, network and private service connection** - `terraform apply`
   from `infra/`, as `terraform.yml` runs it. Everything else sits on
   these.
2. **Secrets** - the same apply makes them and writes the values it owns.
   Put the hand-set values back, from the places their comments name.
3. **Core database** - restore the newest good backup, or a point in time
   within the last 7 days. The services cannot start without it. See
   "Restoring the database" below.
4. **Passports** - check for a missing or damaged bundle, and put back
   any from an earlier version. First of the buckets, because nothing else
   can rebuild a passport.
5. **Processed teaching videos** - the same, second, because the original
   may exist nowhere else.
6. **Teaching images** - run the teaching pipeline again.
7. **Cloud Run services and jobs** - run `deploy.yml`. It runs the
   migrations through the admin job, then deploys.
8. **Load balancer, certificates and DNS** - made by the apply in step 1.
   A new certificate can take an hour to issue.
9. **Scheduled jobs, monitoring and analytics** - last. The service works
   without them.

## Restoring the database

Never restore over the live instance first. Restore into a new instance,
check it, and only then put the same backup back on `quill-core-app`,
because Terraform and every service name that instance.

1. Find the backup to use:

   ```bash
   gcloud sql backups list --instance=quill-core-app --project=quill-medical-app
   ```

2. Make a new instance in London with a private address only, then restore
   the backup into it:

   ```bash
   gcloud sql backups restore <backup id> \
     --restore-instance=<new instance> \
     --backup-instance=quill-core-app \
     --project=quill-medical-app
   ```

   Or, for a point in time within the last 7 days, clone instead:

   ```bash
   gcloud sql instances clone quill-core-app <new instance> \
     --point-in-time=<time, in UTC> --project=quill-medical-app
   ```

3. Check the copy with the admin job's `restore-check` action. Run the
   job with `ADMIN_ACTION=restore-check` and `RESTORE_DB_HOST` set to the
   copy's private address. It compares the copy with the live database
   and prints only yes or no.
4. Restore the same backup onto `quill-core-app`. This overwrites it.
5. Delete the new instance.

## Restoring a file

- **An overwritten or deleted object in a versioned bucket** - list its
  versions, then copy the one wanted back over the live name:

  ```bash
  gcloud storage ls --all-versions gs://<bucket>/<object>
  gcloud storage cp gs://<bucket>/<object>#<generation> gs://<bucket>/<object>
  ```

- **An object deleted in the last 7 days from any bucket with soft
  delete** - bring it back:

  ```bash
  gcloud storage ls --soft-deleted gs://<bucket>/<object>
  gcloud storage restore gs://<bucket>/<object>#<generation>
  ```
