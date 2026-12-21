# Password-reset email (multi-theater edition)

All password-reset emails for every theater are sent from **one mail account that the server owner sets up once**. Theater admins
don't enter mail details and can't see them. An admin only needs their own email address on their profile.

## Which host?

No mainstream VPS host includes a mail server that reliably reaches inboxes. Hosts also restrict outgoing mail to stop spam:

- **DigitalOcean** blocks outgoing SMTP on ports **25, 465 and 587** on every Droplet by default, and recommends a third-party
  email service ([why](https://docs.digitalocean.com/support/why-is-smtp-blocked/)). SMTP from a Droplet does not work out of the box.
- **Hetzner** blocks ports **25 and 465** by default; **587 is open** ([source](https://findstack.com/resources/port-25-blocked-vps)).
  A relay on port 587 works there.
- Running your own mail server on the host is not recommended: it takes ongoing work, and a new server's address usually lands in spam.

So the setup that works is **a VPS where port 587 is open (Hetzner is one) plus a transactional email service** (Amazon SES, Postmark,
Brevo, Mailgun and similar). The service signs the mail (SPF and DKIM) and keeps the sending reputation. Check a host's current rules
before you buy, and test from the server:

```
timeout 5 bash -c 'exec 3<>/dev/tcp/YOUR-SMTP-HOST/587' && echo OPEN || echo BLOCKED
```

## Set it up

1. Create an account with the email service and verify your sending domain, for example `posters.example.com`.
2. Create SMTP credentials there.
3. Put them in `.env` next to `docker-compose.yml` (see `.env.example`): `PUBLIC_URL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`,
   `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`.
4. `docker compose up -d`. The log says "Password-reset email is not set up" or says what is wrong if something is missing or invalid.
5. Lock a test admin out (3 wrong passwords) and check the email arrives.

## Safety

- The server sends at most `RESET_MAILS_PER_HOUR` reset emails an hour (default 100), and one per account every 5 minutes.
- A person can start a theater with any email address, and the address isn't checked. Someone could lock their own theater's admin
  to send a reset email to a stranger. The caps and rate limiting at your reverse proxy keep that small; consider verifying the
  address at sign-up if it becomes a problem.
- An account whose theater has no email, or a server with no mail account, can still be unlocked from the server:
  `docker compose exec posters python -m app.unlock <theater code, or main> <username>`.
