# Discord Setup Guide

Do this first: the bot cannot run without a Discord application, a bot token,
the right intents, and an invite link with least-privilege permissions.
Official docs: https://discord.com/developers/docs

## 1. Create the application

1. Go to https://discord.com/developers/applications and sign in.
2. Click **New Application**, name it (e.g. `KAT Market`), and create it.
3. On **General Information**, note the Application ID for your own records.
   (The code does not read an application-ID env var; you do not need to set
   one anywhere.)

## 2. Create the bot and get the token

1. In your application, open **Bot** in the left sidebar.
2. Click **Add Bot** / **Reset Token** and copy the token.
3. This token is `DISCORD_TOKEN`. Treat it like a password:
   - Put it only in the bot host's environment variables (or local `.env`).
   - Never commit it to git, never paste it in chat, never put it on Netlify.
   - If it leaks, click **Reset Token** immediately — the old one stops
     working — and update the host.

## 3. Intents

KAT Market uses Discord's **default intents**. One privileged intent is
optional:

- **`message_content`** — only needed if you set `KAT_AI_MENTION_MODE=1`,
  which enables KAT AI replies when the bot is mentioned/replied to.
  `/ask` works without it.

To enable it: **Bot** page → **Privileged Gateway Intents** → turn on
**Message Content Intent** → Save. Then set `KAT_AI_MENTION_MODE=1` on the
bot host. If the env var is set but the intent is off in the portal, the bot
will fail to log in — the two must match.

Do not enable other privileged intents (Server Members, Presence); the code
does not need them.

## 4. Invite link (scopes + least-privilege permissions)

The bot needs two OAuth2 scopes: **`bot`** and **`applications.commands`**
(the second is what makes slash commands appear).

Build the invite URL in the portal: **OAuth2 → URL Generator** → tick `bot`
and `applications.commands` → tick only these permissions:

| Permission | Why KAT Market needs it |
| --- | --- |
| View Channel | See the channels it works in |
| Send Messages | Post listings, panels, replies |
| Embed Links | Listing/profile embeds |
| Attach Files | Listing images |
| Read Message History | Context for replies/mentions |
| Add Reactions | Reaction-based UI where used |
| Manage Messages | Delete its own listing messages (sold/removed/rejected) |
| Manage Channels | Create ticket / middleman / setup channels |
| Use Application Commands | Slash commands |

> **Do NOT grant Administrator.** It is not needed, and if the token ever
> leaks, Administrator turns a bad day into a destroyed server. Least
> privilege only.

Copy the generated URL. That is your invite link:

- Use it yourself to add the bot to a server (you need Manage Server
  permission there).
- Put it in `website/config.js` as `DISCORD_INVITE_URL` so the website's
  "Add to Discord" button works (see
  [NETLIFY_DEPLOYMENT.md](NETLIFY_DEPLOYMENT.md)).

Note: the bot also DMs users (notifications, seller updates). DMs need no
server permission, but users who block DMs from server members simply won't
receive them — that is expected behaviour, not a bug.

## 5. Slash commands: global sync

KAT Market syncs slash commands **globally** on startup. There is no
guild-copy step to configure. Consequences:

- After the first start (or after adding new commands), commands can take a
  while to appear in every server — up to about an hour in the worst case.
  This is Discord propagation, not a bug. Restarting repeatedly does not
  speed it up.
- `GUILD_ID` is an optional legacy variable used only to clean up stale
  duplicate guild-scoped commands in the old home guild. You may leave it
  unset. If you set it, use the home server's ID (right-click server icon →
  Copy Server ID, with Developer Mode enabled in Discord settings).

## 6. Owner ID for `/kat` commands (optional)

Set `KAT_OWNER_DISCORD_ID` on the bot host to your Discord user ID to unlock
the global-owner `/kat` commands. Get your ID: Discord Settings → Advanced →
enable Developer Mode, then right-click your name → Copy User ID.

## 7. First run in a server

1. Invite the bot with the URL from step 4.
2. Make sure the bot is running on exactly one host and online in Discord.
3. Run the in-server setup (`/setup`) as an admin of that server: channels,
   staff roles, and features are configured per server. See
   [../ADMIN_GUIDE.md](../ADMIN_GUIDE.md) and
   [../CHANNEL_CONFIGURATION_GUIDE.md](../CHANNEL_CONFIGURATION_GUIDE.md).
4. Staff permissions inside KAT Market are role-ID based and fail closed:
   if staff roles are not configured, staff actions are denied. Configure
   them during setup; see [../STAFF_APPROVAL.md](../STAFF_APPROVAL.md).

## Verification checklist

- [ ] Bot shows online in the server member list.
- [ ] `/help` responds — exactly once.
- [ ] Slash commands appear when you type `/`.
- [ ] A test listing can be submitted and reaches staff review.
- [ ] If `KAT_AI_MENTION_MODE=1`: mentioning the bot gets a reply, and the
      Message Content Intent is on in the portal.

## Common failures

- **`LoginFailure` / improper token:** wrong or reset token. Copy a fresh
  token from the portal into the host's `DISCORD_TOKEN` and restart.
- **Bot online but no slash commands:** the invite was missing the
  `applications.commands` scope — re-invite with a correct URL. Or wait for
  global propagation after a first start.
- **Bot replies twice to everything:** two instances are running with the
  same token. Stop one (check every host you have ever deployed to).
- **Bot can't post / create channels:** missing permissions in that channel
  or category (channel overrides beat server permissions), or the bot's role
  is below the roles/channels it must manage. Fix channel permissions; do
  not "fix" it with Administrator.
- **Mention replies don't work but `/ask` does:** `KAT_AI_MENTION_MODE` and
  the portal's Message Content Intent must both be on.
