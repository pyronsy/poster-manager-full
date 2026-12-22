# Poster Manager (multi-theater edition)

This is the **multi-theater** build: one server hosts many separate theaters. For a single theater on its own server use the
single-site build. Everything in the single-site build is included here, and each theater has its own copy of it.

Tracks movie poster inventory for a theater: which posters you have, how many, and where each movie is in its run.
Crew poster requests are built in (see "What's built").

Written in Python with plain web pages. There is no build step and no JavaScript framework, so changing a page means editing one `.html` file.

## Run it

1. Install Docker Desktop (or Docker on your server/NAS).
2. Optional: copy `.env.example` to `.env` to set your time zone.
3. Start it:

   ```
   docker compose up --build
   ```
4. Open http://localhost:8000. A three-step setup wizard runs on the first visit:
   create the manager account, paste your free TMDB key (https://www.themoviedb.org/settings/api)
   to turn on movie search, then say how many poster cases you have. Steps 2 and 3 can be skipped
   and done later under Settings; without a key you type movies in.
   To use it from phones on your network, open `http://<that computer's address>:8000` instead.

Stop with Ctrl+C. To run it in the background: `docker compose up -d`.

## Run the automated checks

```
docker compose --profile test run --rm test
```

Everything should pass. If anything fails after you change something, the failing test names what broke.

## Troubleshooting

**Settings or accounts disappear when the container restarts.** The settings and data folders aren't saved outside the container.
Managers see a red warning on every page when that is the case, and Settings shows where the data really is.

1. Make sure both folder lines are under `volumes:`. Lines under `environment:` are silently treated as settings, not folders,
   and nothing is saved. A correct example, using the published image:

   ```yaml
   services:
     posters:
       image: ghcr.io/your-name/poster-manager:main
       restart: unless-stopped
       ports:
         - "8010:8000"
       environment:
         - TZ=America/New_York
       volumes:
         - ./data/posters:/config
         - ./data/postersdata:/data
   ```
2. Extract the zip first and run Docker from the extracted folder. Don't run it from inside the zip.
3. Start it with `docker compose up -d` (or `docker compose up --build`) from the folder that holds `docker-compose.yml`.
   After that, `config` and `data` folders should appear next to that file, and `config.json` appears inside `config` after first start.
   Don't start it with Docker Desktop's Run button on the image, or from a different compose file: those don't use the
   `./config:/config` and `./data:/data` lines.
4. If you use Portainer, Synology Container Manager or similar, relative paths like `./data` may point somewhere
   unexpected. Replace `./data:/data` with a full path to a folder you choose (on Windows, for example
   `C:/Users/you/poster-data:/data`).
5. On Windows, Docker Desktop must be allowed to use the drive the folder is on (Docker Desktop, Settings,
   Resources, File sharing, or use the WSL 2 backend), and the folder shouldn't be on a network drive.

Useful checks:
- `docker compose logs posters` shows "[poster-manager] settings folder ..." and "data folder ..." lines saying whether
  `/config` and `/data` are writable and connected to folders on your computer.
- `docker compose config` prints the compose file as Docker reads it, and reports typos.
- `docker compose down` keeps your data. Only deleting the `config` and `data` folders removes it.

## Backups

Everything lives in two folders next to `docker-compose.yml`: `config/` (settings and the login key) and `data/` (the database and saved pictures). Copy both to back up; put them back to restore.
Stop the app first for the safest copy.

## Settings file

Everything you set in the app (TMDB key, area names, label timing, planner numbers) is saved in `config/config.json`,
a plain text file in the settings folder (`/config` in Docker). It is created on first start. Updating from an earlier version moves an existing `config.json` and login key over from the data folder automatically. To edit it by hand, stop the app first, keep the
quotes and commas, then start it again; if the file has a typo the Settings page says so and the app uses the defaults.
Delete the file to go back to the defaults. It can contain your TMDB key, so don't post it anywhere.
Installs from earlier versions carry their saved settings over automatically.

## Poster pictures

Managers can paste an image link on any poster variant. The app downloads the picture and keeps its own copy in
`data/images/` (so it still shows if the other website changes or goes offline). A copy is deleted automatically when
the variant or its movie is deleted, or when the picture is replaced or removed; if two variants use the same picture,
it stays until both are gone. The pictures are in `data/images/`, which is part of your backup.

Because the server fetches whatever address a manager types, it only accepts JPEG, PNG, GIF and WebP pictures up to 8 MB,
only the standard web ports, and refuses links to private addresses on your own network. If your pictures live on
something at home (a NAS, say), open `config/config.json`, set `"allow_private_image_hosts"` to `true`, and restart.

## What's built

- Manager and crew logins; managers create accounts and reset passwords; new people choose their own password at first sign-in
- First-run setup wizard, and a Settings page for managers (TMDB key, poster cases)
- Poster cases: how many inside and outdoor cases you have, an editable name for each area, and a nickname for each case (all under Settings)
- Weekly layout planner: suggests every case for the week (outdoor cases and 5-star inside cases only get titles that have already opened), lets managers edit any case by hand, warns when the plan needs more copies than are in stock, and locks the week when it looks right
- A fixed 1 to 5 star traffic rating for each inside case, set by an admin in Settings (it stays as set until changed); the planner puts the most anticipated titles in the highest-rated cases
- Crew can ask for a title that is not in inventory (nothing is added to inventory; managers see it under Active requests). Only managers add titles.
- Crew poster requests: anyone can ask for a poster and pick a specific design by its saved picture (or any design), each title has a separate line for each poster kind (one-sheet, standee, bus shelter, banner), lines are first come, first served (ordered only by when each person asked), people past the number of copies in stock are shown as short, and a manager marks a poster as given (which takes one copy out of stock; Undo puts it back)
- Movie search through TMDB, add by photo of the poster (Google Cloud Vision), or add by hand
- Poster variants per movie (one-sheet, standee, bus shelter or banner), +/- counts, exact counts, "leave out of case rotation"
- An optional picture per variant: a manager pastes the web address of a picture of that design, the app saves a copy on the server, and the picture shows on the movie page and in the weekly layout. The copy is kept until that poster is deleted or its picture is changed
- Run status per movie (later release, upcoming, showing, leaving soon, pull now) and an Awaiting stock list
- Activity log of who changed what

Not built yet: live sync between devices, home-screen install.

## Profile

Everyone, including admins, can change the name shown to the crew on their **profile** page (the bell's neighbour at the top
right). The username used to sign in doesn't change. Admins and managers can still see it on the Crew page. Name changes are
recorded in the activity log. Password and (for admins) email changes are on the same page.

## Page design

Everyone has a **Design** link at the top right (next to their name) for their own page design. Admins also get **Page design and branding** under Settings for the site-wide default, which is all the sign-in page uses.

- **Live preview:** the Design pages show a sample (text, buttons, a table and the section order) that changes as you pick options, and the page itself changes too. Nothing is saved until you press Save.
- **Look and feel:** light, dark or match the device; a colour theme (seven themes inspired by theatre chains such as AMC, Regal, Cinemark, Marcus, Alamo Drafthouse, Cineplex and Landmark, or any custom accent colour; they are rough approximations picked by eye, not official brand colours, and the chains aren't connected to this app); text size (small to extra large); spacing (compact, normal, roomy).
- **Page layout:** page width (narrow to full width), tables or cards everywhere (phones always get cards), and hiding the Poster, Design, Asked, Person or Given columns in tables.
- **Sections:** on Active requests, Request a Poster and a movie's page, each section can be moved up or down and hidden. Hidden sections are only hidden; nothing is removed.
- **Branding (admins):** the name shown in the top bar and a logo (PNG, JPEG, GIF or WebP up to 512 KB; SVG is refused).
- **Two levels:** the site design is the default. A person's own choices override it option by option ("Use the site's" leaves an option alone). An admin can turn personal page design off so everyone sees the site design. Each theater has its own design and logo.

## Notifications and confirming receipt

- Everyone has a **Notifications** bell (🔔) at the top right, next to their name. A number on it shows how many things are waiting. The number is **red** when a poster has been given to you and you haven't accepted it yet, and amber when posters are only ready to pick up.
- **Ready for you:** when a person is far enough up the line to get a copy and the movie's pull date has come, the poster shows
  here as ready, so they know to ask a manager for it.
- **Confirm you received it:** after a manager marks a poster as given, it shows here with an **Accept, I received it** button.
  Until the person accepts, it stays on their Request a Poster list and under "Given, waiting for the person to confirm" on
  **Active requests**, where a manager can still Undo it.
- **Accepting moves the request to Request History**, which is now the archive of confirmed requests. A confirmed request can't be undone.
- Posters given before this feature existed were archived automatically when the app was upgraded.
- Notifications are shown in the app only. Nothing is emailed.

## Giving posters out, and pull dates

- **Posters are only given on or after the movie's pull date.** On **Active requests**, a movie whose pull date is
  in the future, or not set, shows "Can't be given yet" instead of the **Mark as given** button, and the server refuses the
  request too. There is no override: change the pull date on the movie page if it is wrong.
- **Pull dates fill in by themselves from the layouts.** When a title has opened (its opening date has come) and has no pull
  date, and it was on a **locked** weekly layout but is not on the next locked week's layout, its pull date is set to
  the Friday of that next week, as long as that is on or after its opening date. The activity log records each automatic change.
  Dates set by hand are never replaced. Draft (unlocked) layouts are ignored, so lock each week's layout.
- The update runs when the inventory, Active requests or the layout lock is used, and when the app starts. It only looks at
  weeks that have already started, and it needs a locked layout for the week the title dropped off.

## Entering requests for other people, and older requests

- **Admins only** can add a request on behalf of someone else (to stop line-jumping or padding a line): on the request page for a
  movie, pick the person from **Add someone to the line**, or choose **Request for** on the "title not in inventory" page.
  Managers and crew can only ask for themselves, and the server refuses anything else.
- **Admins only** can also fill in **Date it was really asked** and, optionally, **Time of day**. Use it to enter requests made on paper or by
  message before the app was in use. That date, not today's, sets the request's place in line, so earlier asks come first.
  Leave the time blank and the request gets the current time of day, so two old requests entered for the same date keep the order you entered them. Times are the server's local time. Dates in the future or before the year 2000 are refused.
- A dated request for a title that isn't in inventory keeps its date when the title is later added.
- Every entry is recorded in the activity log, including the date given.
- People who are inactive or waiting to be verified can't be chosen.

## Archive, request notices and ranking

- **Active requests are in three groups** (managers): 1) pulled titles waiting for distribution, 2) other titles in inventory, 3) titles not in inventory. Titles given out and waiting for the person to accept are listed after them.
- **Fix title link (managers).** On Active requests, a title with no TMDB link shows **Fix title link**. It searches TMDB again and links the right page. For a title in inventory, nothing about the requests changes. For a title not in inventory, every waiting request typed in with that title is linked, each keeping its original date and place in line, and if the page is already in inventory they become normal requests there at their original times. A title not in inventory can also be connected to a title that is, by choosing it from the inventory list on the same page (useful when the spelling differs); the requests keep their original times and place in line.
- **Layout weeks run Friday to Thursday** so they line up with release dates. Layouts saved with Monday weeks are moved to the Friday of the same calendar week automatically.
- **Archive shows every request** for each archived title: given out (and whether it was received), short (no stock remaining, voided, or still waiting with nothing to give), and cancelled.
- **Archive tab (managers only).** Titles in pull status with a count of 0, and pull-status titles that still have copies but no open requests, move to the Archive by themselves (the sweep runs with the pull-date update). Managers can archive or restore a title by hand; a restored title is kept active and is not swept again. Archived titles stay requestable.
- **Notice on requesting.** If the title is pulled or past its release date and that poster kind has no stock, the requester sees: "This title is either already removed and distributed, or a poster was never received. Management may void this request."
- **Highly requested notice.** If waiting requests exceed stock (or a chosen design is picked by more people than it has copies), the requester sees: "This is a highly requested title. Please note requests are first come, first served, and there may not be enough posters to go around."
- **Void (managers).** A waiting request for a poster kind that was never stocked (tracked in a history table) can be voided.
- **No stock remaining (managers).** Closes a request and shows the requester "We're sorry, but there were more requests ahead of you than we had posters. Good luck next time." in their notifications, where they dismiss it.
- **Who is guaranteed a poster.** The first N people in line are guaranteed (N = total stock for that kind); everyone after is Short. People who chose a specific design get it first; "Any design" people get what is left, and their drop-down lists only designs with copies left. If a guaranteed person's design ran out they are asked to change design or cancel (a notification appears); cancelling frees the stock for the next person.
- **Changing design** is allowed to a design whose stock exceeds the other waiting requests for it, and keeps the place in line. **Cancelling and asking again for the same poster within 30 minutes** restores the original place (not for requests closed by management or voided).
- **Layouts.** Only one-sheets can be placed in cases. The automatic suggestion leaves out titles that have a standee, bus shelter or banner in stock unless "Include titles that also have Standees, Bus Shelters and Banners" is ticked.
- **Multi-theater notes.** Each theater has its own archive, history and requests. The shared design library accepts all four poster kinds, and an older platform database is upgraded automatically at start. Picture files stay in the shared library when a variant or title is deleted, since other theaters may reuse them.

## Add a movie by photo

On **Add a movie**, managers press **Add by photo of the poster** and take (or choose) a picture of a poster. The app sends
it to Google Cloud Vision's web detection (reverse image search), turns what Google says it is into guesses at the title, looks those
up in TMDB, and shows the best matches. The manager picks the right one, enters how many copies they have, and it is added. Nothing is added without that choice.
The picture link Google matched is also kept: the app downloads it (the same safety checks as pasted links) and saves it on a
poster design called **From photo** with that many copies. If the first link fails it tries up to two more. If none can be saved, the
movie and design are still added, with a message saying no picture was saved. Photographing a poster whose picture is already on a design
adds the copies to that design instead of making a second one. Rename the design on the movie page.

Step-by-step setup is in [docs/GOOGLE-VISION.md](docs/GOOGLE-VISION.md). In short (an admin does this once, under **Settings, Photo search**):
1. In Google Cloud, create or pick a project, enable the **Cloud Vision API**, and turn on billing (Google requires it, even though the first 1,000 searches a month are free).
2. Create an **API key** (APIs & Services, Credentials) and restrict it to the Cloud Vision API.
3. Paste the key in Settings. Also set the monthly limit (900 by default), so the app stops before the free allowance runs out.
   Check Google's current prices at https://cloud.google.com/vision/pricing.

Notes: each photo uses one search, even when Google finds nothing. The count is by calendar month (UTC). Photos are sent to Google
and are not kept by this app. On phones the page shrinks big photos before sending. The key is saved in `config.json`, or you can set
`GOOGLE_VISION_API_KEY` in the environment. TMDB is still needed for the matching step.

## Several theaters

Anyone who opens the site can press **Sign up your theater** on the sign-in page (`/new-theater`). They choose a theater name,
and create that theater's admin account. From then on each theater behaves like a separate site:

- Every theater has its **own database and settings**: inventory, cases and ratings, layouts, crew, requests, notifications,
  activity, its own TMDB and Google Vision keys and its own self sign-up switch. Password-reset email is the one thing they share: it is sent from the server's own mail account. Nobody can see or
  change another theater's data, and admins only manage the theater they created.
- Signing up gives the theater a **theater code** (the name plus a few random characters, for example
  `riverside-cinema-3fa9c1`). People sign in with the code, their username and password. The code is remembered on that
  device. The sign-in page never lists theaters, and a wrong code, username or password all give the same message.
  Usernames only need to be unique within a theater.
- Your existing install is the **main location**: leave the theater code blank to sign in to it. Only it shows the server's
  storage details in Settings.
- **Crew self sign-up** (`/signup`) asks for the theater code. It works only for theaters whose admin left **Self sign-up** on,
  and each theater has its own 7-day verification and 25-account limit. A closed or unknown code gets the same answer.
- **Shared poster designs:** when any theater saves a picture for a variant, the design joins a shared library.
  A theater adding the same title (matched by TMDB id, or by title) sees "Designs other theaters already added"
  and can pick one with a click, or add a new picture the usual way. Only the design name, type and picture are shared,
  never which theater added it. Pictures live in one shared folder, so they are never copied.
- New theaters keep their files in `data/locations/<code>/` and `config/locations/<code>/`. Back up both folders.
- Theater sign-up is open to anyone who can reach the site and there is no limit on attempts, so don't expose it to the
  internet without a reverse proxy that rate-limits (see docs/REMOTE-ACCESS.md).

## Site admin (the server owner)

The site admin is whoever runs the server. It is separate from every theater: it can't sign in to a theater, and can't see a
theater's inventory, requests or layouts. It signs in at `/site/login` (not linked from anywhere) and can:

- see every theater: name, code, number of accounts and admins, locked and unverified accounts, database size, last activity, and
  whether it **needs repair**;
- **unlock** any account and issue a temporary password (shown once; the person must choose their own at sign-in);
- fix an admin's **email address**, or **add an admin** to a theater that has none;
- **rename** a theater (the sign-in code never changes) or **switch it off** (nothing is deleted; it only stops sign-ins);
- run **Check and repair**: create a missing database or settings file, bring the database up to date, check it for damage and rebuild
  its indexes. It never deletes data. Damage means restoring from a backup (`deploy/HETZNER.md`, step 11).

Every action is written to the site log (`/site/log`) and to the theater's own activity log as "site admin NAME", so a theater can see
what was done. Accounts are made on the server only:

```
docker compose exec app python -m app.siteadmin create YOUR-NAME      # asks for a password of 12+ characters
docker compose exec app python -m app.siteadmin password YOUR-NAME
docker compose exec app python -m app.siteadmin unlock YOUR-NAME      # 5 wrong passwords block sign-in for 15 minutes
docker compose exec app python -m app.siteadmin list
```

## Putting it on a server

The `deploy/` folder is a ready-made setup for one Ubuntu server: the app, automatic HTTPS (Caddy), nightly backups of every
theater, optional encrypted off-site copies, a firewall and automatic security updates. **`deploy/HETZNER.md`** walks through it
step by step, including the site admin account, backups and a restore practice run. `deploy/deploy.sh user@server` sends the app and
starts or updates it. Backups are made by `python -m app.backup` (and restored with `python -m app.backup restore FILE`).

## Creating accounts


- **Self sign-up:** the sign-in page links to **Create a crew account**. The person enters their theater's code, picks a username and password, but the
  account is **unverified**: it can't sign in until a manager or admin presses **Verify** on the Crew page (or **Reject**
  to remove it). Unverified accounts are deleted automatically after 7 days.
- **Limit:** at most 25 unverified accounts can wait at once. When the list is full, the sign-up page says so, and only a
  manager or admin can add people (verifying or rejecting someone frees a place).
- Verified crew can browse and request posters; they can't open Crew, Settings or the manager pages. Managers and admins are
  created by an admin (Crew page, or by changing a crew member's role). Accounts made by hand are verified from the start.
- Admins can turn self sign-up off under **Settings, Self sign-up**.

## Locked accounts and password resets

- **3 wrong passwords lock an account.** Counting is per account and resets after a good sign-in. A locked account can't
  sign in, even with the right password, until it is unlocked.
- **Crew and managers:** an admin opens **Crew**, sees a *Locked* tag, and presses **Unlock and reset password**. That shows
  a temporary password, which the person replaces at their next sign-in. Managers can't unlock.
- **Admins:** every admin must have an email address (asked at first-time setup and when you create an admin; add it on your profile if
  you started before this existed). When an admin is locked, a one-hour, one-time reset link is emailed to them
  (at most one every 5 minutes). The link opens a page where they choose a new password, which also unlocks the account.
- **Email comes from the server:** every theater's reset emails are sent from one mail account the server owner sets up in `.env`
  (`PUBLIC_URL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`). Theater admins
  enter nothing and can't see it. Reset links are built from `PUBLIC_URL`, not from whatever address a visitor typed.
  The server sends at most `RESET_MAILS_PER_HOUR` (default 100) reset emails an hour. Which host to use, and why some
  hosts block outgoing mail, is in **docs/EMAIL.md**.
- **Server has no mail account, or the admin can't reach the inbox?** On the server run
  `docker compose exec posters python -m app.unlock <theater code, or main> <username>`. It unlocks the account and prints a
  temporary password. This is the "Locked out" route.
- Anyone who knows a username can lock that account by guessing wrong passwords on purpose. That is the
  price of locking; the person gets back in with the steps above.

## Where things live

| To change... | Edit |
|---|---|
| What a page looks like | `app/templates/*.html` |
| Colors and spacing | `app/static/style.css` |
| When "upcoming" / "leaving soon" start | the two numbers at the top of `app/status.py` |
| What a page does | `app/main.py` |
| Database layout | `app/schema.sql` |
| When "upcoming" / "leaving soon" start, and how the planner weighs titles | Settings, or the numbers in `config/config.json` |
| The planner's ranking rules (not just its numbers) | `app/planner.py` |
| Starting case counts offered by the wizard | `DEFAULT_COUNTS` in `app/cases.py` |
| Settings saved in the app (TMDB key, area names, label timing, planner numbers) | `config/config.json` |

## Before putting it on the internet

To reach it from outside your network, follow [docs/REMOTE-ACCESS.md](docs/REMOTE-ACCESS.md). This is still a test build, so read its security notes first. Still missing: HTTPS (via a reverse proxy),
and a backup routine.
