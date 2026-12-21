# Deploying the multi-theater app on Hetzner

This guide takes you from nothing to a running server with HTTPS, nightly backups and a site admin account. Allow an hour or two.
Everything runs from one folder of files in `deploy/`:

| File | What it does |
|---|---|
| `cloud-init.yml` | Sets up a fresh Ubuntu server: Docker, firewall, automatic security updates, SSH keys only |
| `docker-compose.yml` | Runs the app, Caddy (HTTPS), the nightly backup and, optionally, encrypted off-site copies |
| `Caddyfile` | Tells Caddy your domain; it gets and renews the HTTPS certificate by itself |
| `.env.example` | Every setting you need to fill in (becomes `.env` on the server) |
| `deploy.sh` | Sends the app to the server and starts or updates it |

**Heads up:** I wrote the Hetzner and Docker steps from general knowledge and from the sources named below. Hetzner's screens and
product names change, and I couldn't try any of it on a real account. Treat each step as a checklist and read what the screen says.

## 1. What you need first

- A **Hetzner Cloud** account. New accounts can be asked to verify their identity before the first server
  ([source](https://betterstack.com/community/guides/web-servers/digitalocean-vs-hetzner/)), so do this a day ahead.
- A **domain name** you can edit DNS for (for example `posters.example.com`).
- A **transactional email service** for password-reset emails (Amazon SES, Postmark, Brevo, Mailgun...). See `docs/EMAIL.md`.
  Hetzner leaves SMTP port 587 open but blocks 25 and 465 by default ([source](https://findstack.com/resources/port-25-blocked-vps)),
  so use 587 (STARTTLS).
- **Off-site storage** for backups: an S3-style bucket (Backblaze B2, Hetzner's own object storage, AWS S3...) or anything
  rclone can write to.
- An **SSH key** on your computer. If you have none: `ssh-keygen -t ed25519`, then show it with `cat ~/.ssh/id_ed25519.pub`.
- On your computer: `ssh` and `rsync` (built into macOS and Linux; on Windows use WSL).

## 2. Choose the server

- **Location:** a US one (Ashburn or Hillsboro) if your theaters are in the US. US locations include only about **1 TB** of
  traffic a month, against 20 TB in Europe; extra traffic is billed ([source](https://betterstack.com/community/guides/web-servers/digitalocean-vs-hetzner/)).
  Poster pictures are the bulk of the traffic; 400 theaters should stay well under 1 TB, but watch the usage graph in the first month.
- **Size:** start with **4 vCPU and 8 GB of RAM** and about **160 GB of disk**. That's my estimate for 400 small theaters, not a
  measurement. You can resize a Hetzner server later, so start here and look at `docker stats` and `df -h` after a month.
- **Dedicated vCPU:** Hetzner's shared-CPU servers varied in speed between test runs, and their dedicated-vCPU line avoids that
  ([source](https://betterstack.com/community/guides/web-servers/digitalocean-vs-hetzner/)). Pick dedicated if the price difference is small to you.
- **Image:** Ubuntu 24.04. Prices change and rose in 2026, so read the current numbers at hetzner.com/cloud.
- **Do not rely on Hetzner's paid "backups" option as your only backup.** The nightly backups below are what you restore from.

## 3. Create the server

First open `deploy/cloud-init.yml` and replace `ssh-ed25519 REPLACE-WITH-YOUR-PUBLIC-KEY you@example.com` with the line from
`cat ~/.ssh/id_ed25519.pub`. **If you skip this you'll be locked out**, because the file turns off password logins.

**In the Hetzner console:** Servers, Add Server. Choose the location, image (Ubuntu 24.04) and type. Paste the whole of
`cloud-init.yml` into the **Cloud config** box. Name the server and create it.

**Or with the `hcloud` command line tool** (run `hcloud server-type list` and `hcloud location list` for the exact names):

```
hcloud server create --name posters --type TYPE --image ubuntu-24.04 --location LOCATION \
  --user-data-from-file deploy/cloud-init.yml
```

Note the server's IPv4 address. Setup takes a few minutes after it first boots. Check with:

```
ssh deploy@SERVER-IP 'cloud-init status --wait && docker --version'
```

## 4. Hetzner firewall (a second wall)

In the console create a **Firewall** that allows inbound TCP **22**, **80**, **443** and UDP **443**, and apply it to the server.
If your home or office address is fixed, allow port 22 only from it. (The server also has its own firewall from `cloud-init.yml`.)

## 5. Point your domain at the server

At your DNS provider add an **A record** for your domain (`posters.example.com`) with the server's IPv4 address. If the server has
IPv6 you can add an AAAA record too. Wait until `ping posters.example.com` shows the right address. Caddy can't get a certificate
until this is true.

## 6. Fill in `.env`

On your computer:

```
cp deploy/.env.example deploy/.env
```

Edit `deploy/.env`: at least `DOMAIN`, `PUBLIC_URL` and the `SMTP_*` lines from your email service. Then copy it to the server:

```
ssh deploy@SERVER-IP 'mkdir -p /opt/poster-manager/app/deploy'
scp deploy/.env deploy@SERVER-IP:/opt/poster-manager/app/deploy/.env
ssh deploy@SERVER-IP 'chmod 600 /opt/poster-manager/app/deploy/.env'
```

Test that the server can reach your email service on port 587 (replace the host):

```
ssh deploy@SERVER-IP "timeout 5 bash -c 'exec 3<>/dev/tcp/YOUR-SMTP-HOST/587' && echo OPEN || echo BLOCKED"
```

If it says BLOCKED, ask Hetzner support, or use an email service with an alternative port.

## 7. Deploy

From your computer, in the project folder:

```
deploy/deploy.sh deploy@SERVER-IP
```

The first run builds the app image and starts four things: the app, Caddy, the backup service (and the off-site copier if
you turn it on). Caddy fetches the HTTPS certificate on first start. Then open `https://YOUR-DOMAIN/health`. It should answer
`{"ok":true}`. If it doesn't, see "When something is wrong" at the end.

## 8. Create your site admin account

The site admin is you, the person running the server. It is not part of any theater. Make it on the server:

```
ssh deploy@SERVER-IP
cd /opt/poster-manager/app/deploy
docker compose exec app python -m app.siteadmin create YOUR-NAME
```

You'll be asked for a password twice (12 characters or more). Then sign in at `https://YOUR-DOMAIN/site/login`.
From there you can see every theater and repair one: unlock an account with a temporary password, fix an admin's email address, add
an admin to a theater that lost its own, rename or switch off a theater, and run a database check. You can never open a theater's
inventory, requests or layouts, and everything you do is logged both on the site log and in the theater's own activity log.

If you get locked out (5 wrong passwords block sign-in for 15 minutes) or forget the password:
`docker compose exec app python -m app.siteadmin unlock YOUR-NAME` or `... password YOUR-NAME`.

**The first visitor to the site creates the "main" theater.** On a brand-new server the sign-in page sends the first
visitor to the first-time setup, which makes an admin for the main theater. Visit the site yourself right after step 7 so that
person is you, or press **Sign up your theater** to make a first real theater instead.

## 9. Check that it all works

1. `https://YOUR-DOMAIN` loads with a padlock.
2. Sign up a test theater, and sign in with its theater code.
3. Lock its admin (three wrong passwords) and check that the reset email arrives and the link works.
4. Sign in to `/site` and see the test theater in the list. Run **Check and repair** on it.
5. `docker compose logs backup` shows `[backup] nightly at 03:30`. To test a backup now:
   `docker compose exec backup python -m app.backup` then `ls -la /opt/poster-manager/backups`.

## 10. Off-site backups

The nightly backup (databases and settings, including the login key and any saved API keys) is kept 14 days on the server itself.
That does not survive losing the server, so also copy it off. The `offsite` service sends the backups and the saved pictures to a bucket,
**encrypted with your own passphrase before they leave the server**, every 6 hours. Only new files are sent.

Example with Backblaze B2 (any S3-style storage works the same way):

1. Create a **private** bucket and an application key that can read and write only that bucket. Note the key ID, the key, and the
   bucket's S3 endpoint.
2. Choose a long passphrase and a second "salt" passphrase. Run each through this on the server and keep the output:

   ```
   docker run --rm rclone/rclone obscure 'your passphrase'
   ```

3. Put them in `.env` on the server:

   ```
   COMPOSE_PROFILES=offsite
   OFFSITE_PATH=your-bucket/poster-manager
   RCLONE_STORE_TYPE=s3
   RCLONE_STORE_PROVIDER=Other
   RCLONE_STORE_ENDPOINT=s3.us-west-004.backblazeb2.com
   RCLONE_STORE_REGION=us-west-004
   RCLONE_STORE_ACCESS_KEY_ID=...
   RCLONE_STORE_SECRET_ACCESS_KEY=...
   OFFSITE_PASSPHRASE=(the obscured passphrase)
   OFFSITE_SALT=(the obscured salt)
   ```

4. `docker compose up -d`, then `docker compose logs -f offsite`. Check the bucket shows scrambled file names.

**Store the original passphrase and salt in a password manager that is not on this server.** Without them nothing off-site can be opened.

## 11. Practice a restore (do this once, now)

A backup you have never restored is a guess. These steps replace everything with the latest backup, so do the practice on a test server
or accept the data will go back to that moment.

```
cd /opt/poster-manager/app/deploy
ls /opt/poster-manager/backups                      # pick a file, e.g. poster-20261207-033000.tar.gz
docker compose stop app backup caddy
docker compose run --rm --no-deps -v /opt/poster-manager/backups:/backups:ro app \
  python -m app.backup restore /backups/poster-20261207-033000.tar.gz
docker compose up -d
```

- **One damaged theater only:** open the archive and copy just its database back while the app is stopped:
  `tar -xzf FILE -C /tmp data/locations/THEATER-CODE/posters.db`, then copy it over
  `/opt/poster-manager/data/locations/THEATER-CODE/posters.db`. A site admin's **Check and repair** tells you which theaters need this.
- **Lost server:** create a new one (steps 3 to 7), restore, and bring the pictures back from off-site:
  `docker compose run --rm --no-deps -v /opt/poster-manager/data:/data --entrypoint rclone offsite copy offsite:images /data/images`.
  Pictures are only needed if the old disk is gone. Your `.env` (kept on your computer) has everything else the new server needs.
- Restoring also brings back the login key, so people stay signed in.

## 12. Updating the app

Change the files on your computer (or unzip a new version over them), then run `deploy/deploy.sh deploy@SERVER-IP` again. Data, settings and
`.env` are never touched. The app upgrades each theater's database by itself when it starts. To roll back, redeploy the older files.

Keep the operating system patched: the server installs security updates automatically, and `sudo apt update && sudo apt upgrade` plus a
reboot once a month does the rest.

## 13. Keeping an eye on it

- Add `https://YOUR-DOMAIN/health` to an uptime monitor (UptimeRobot, Better Stack...) that emails you.
- Every few weeks: `df -h /opt/poster-manager`, `docker stats --no-stream`, and the traffic graph in the Hetzner console.
- `docker compose logs --tail 100 app` for errors. `docker compose logs backup offsite` to confirm the backups still run.
- Check the **Needs repair** column on the site admin page after each upgrade.

## 14. Before you tell people about it

- **Rate limiting is still missing.** The app locks an account after 3 wrong passwords, but doesn't limit how fast one address can
  try sign-ups, new theaters or passwords. Put a service with rate limiting in front (for example Cloudflare's proxy with rules for
  `/login`, `/signup`, `/new-theater` and `/site/login`), or add limits in Caddy. Without it, someone can create thousands of empty theaters.
  If you put Cloudflare in front, set its encryption mode to Full (strict).
- Theater sign-up is open to anyone and the admin's email address is not verified. See the Safety section of `docs/EMAIL.md`.
- Keep `.env` private (it holds the email password and storage keys), and never put it on GitHub.
- Only you should know the site admin password. Use a long one.

## When something is wrong

| What you see | Try |
|---|---|
| The browser says the certificate is wrong, or the site doesn't load | `docker compose logs caddy`. Usually the DNS record doesn't point at the server yet, or ports 80/443 are blocked in the Hetzner firewall |
| `502 Bad Gateway` | `docker compose ps` and `docker compose logs --tail 100 app`. The app is still starting or crashed |
| `docker compose` says `PUBLIC_URL` or `DOMAIN` is missing | `.env` isn't in `/opt/poster-manager/app/deploy/` or that line is empty |
| Reset emails never arrive | The log line at startup says whether mail is set up. Re-run the port 587 test in step 6. Check spam. Check your email service's sending log |
| A theater says it has a problem | `/site`, open it, **Check and repair**. If it reports damage, restore that theater (step 11) |
| You can't sign in to `/site` | Wait 15 minutes, or `docker compose exec app python -m app.siteadmin unlock YOUR-NAME` |
| The disk is almost full | `du -sh /opt/poster-manager/*`. Lower `BACKUP_KEEP_DAYS`, or resize the server's disk in the Hetzner console |

## Sources

- [Better Stack: DigitalOcean vs Hetzner](https://betterstack.com/community/guides/web-servers/digitalocean-vs-hetzner/): US locations, traffic included, shared vs dedicated CPU, identity checks
- [Findstack: port 25 blocked on your VPS](https://findstack.com/resources/port-25-blocked-vps): Hetzner blocks ports 25 and 465, leaves 587 open
