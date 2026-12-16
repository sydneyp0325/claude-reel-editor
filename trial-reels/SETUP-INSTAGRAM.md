# Set up trial reel posting (one time, ~15 minutes)

Posting goes straight through Meta's API, because only Meta's API can post a reel **as a trial reel**. You need two things: an Instagram token (Part A) and a Cloudflare storage bucket (Part B). Meta downloads each video from a link, so the bucket holds each video for a few minutes and the script deletes it right after.

Everything goes into one file: `reel-editor/.env` (never committed to git):

```
IG_USER_ID=
IG_ACCESS_TOKEN=
R2_ACCOUNT_ID=
R2_ACCESS_KEY_ID=
R2_SECRET_ACCESS_KEY=
R2_BUCKET=reel-uploads
WORKER_URL=            (written by worker-setup, only for scheduling)
```

---

## Part A: Instagram token (Meta)

This is the route that works (Meta's "Unified login" setup). It produces a token that **never expires**.

1. **Check your account type.** In Instagram, go to Settings › Account type and tools. Your account must be a **Professional** account (Creator or Business).
2. Go to **developers.facebook.com** › **My Apps** › **Create app**.
   - Use case: **"Manage messaging & content on Instagram"**.
   - Pick your business portfolio, name the app (e.g. `Trial Reels Poster`), then **Create app**.
3. On the app dashboard, click **"Customize the Manage messaging & content on Instagram use case"**. You can also get there from **Use cases** › **Customize**.
4. **Permissions and features** tab: scroll to the lowercase `instagram_…` rows and click **Add** on the basic permission and the **content publish** permission (`instagram_content_publish` / `instagram_business_content_publish`).
5. **API setup with Unified login** tab. Ignore "API setup with Facebook login" and the "Facebook Login for Business" menu item.
   - **Add the account as a tester:** when prompted (or under **App roles › Roles › Add people**), choose **Instagram Tester** and enter your Instagram username. Accept the invite at **instagram.com/accounts/manage_access/** › **Tester Invites**, or in the app under Settings › Website permissions › Apps and websites › Tester invites.
   - **Add account** › log in with your Instagram account.
   - **Step 1, configuration:** if "Generate token" says *"Select a configuration in Step 1"*, scroll up to Step 1. Use the template **"Instagram API (Unified Login)"** (System-user access token, *Token will never expire*). Check that its Permissions include `instagram_content_publish`, then click **Create from template** and select it.
   - Click **Generate token** next to your account, pick the Instagram account (and any ad account if it insists), and copy the token. It starts with **`EAA`**.
6. In `.env`:
   - `IG_ACCESS_TOKEN=` the token. Paste it into the file, never into chat.
   - `IG_USER_ID=` the number shown under the account name on that page (it starts with 1784…).
7. Leave the app in **Development mode**. Posting to your own tester account doesn't need app review.

(Instagram Login tokens starting with `IG` also work; the script picks the right Meta host from the prefix. Those last 60 days: `post_trials.py refresh`.)

---

## Part B: Cloudflare R2 bucket

1. Go to **dash.cloudflare.com › R2 Object Storage** and enable R2 if needed. The free tier covers this, since files exist for minutes.
2. **Create bucket**, name it `reel-uploads`, keep the defaults. Keep it **private**: no public access. The script gives Meta a signed link that expires in one hour.
3. Optional: bucket **Settings › Object lifecycle rules** › delete objects 1 day after upload.
4. Copy the **Account ID** from the R2 overview page into `R2_ACCOUNT_ID=`.
5. **Manage API tokens › Create API token**: **Object Read & Write**, bucket **`reel-uploads`** only.
   - Copy the **Access Key ID** into `R2_ACCESS_KEY_ID=`.
   - Copy the **Secret Access Key** into `R2_SECRET_ACCESS_KEY=`. Cloudflare shows it once.

---

## Part C: Check it

Save `.env`, then say "check Instagram posting setup", or run:

```bash
python3 trial-reels/scripts/post_trials.py check
```

Prints the account, today's posting quota, an R2 upload/link/delete test, and **READY**.

## Part D: Scheduling (optional, one time)

Scheduled trials are posted by a small Cloudflare Worker (`trial-reels/worker/`), so the Mac can be off at post time. It lives in the same Cloudflare account as the `reel-uploads` bucket. It wakes every minute, posts any trial whose time has come, and deletes the video from the bucket once it's live.

1. Log Wrangler in to the Cloudflare account that holds the bucket. In the browser, first sign in to dash.cloudflare.com as that account (sign out of any other), then run:
   ```bash
   npx wrangler login
   ```
2. Say "set up trial scheduling", or run:
   ```bash
   python3 trial-reels/scripts/post_trials.py worker-setup
   ```
   This deploys the worker and gives it the Instagram token and account ID from `.env` as Cloudflare secrets (encrypted; they never go in git). It also saves the worker's address to `.env` as `WORKER_URL`.
3. `post_trials.py check` should now print **SCHEDULE_READY**.

If you ever replace the Instagram token in `.env`, run `worker-setup` again so the worker gets the new one.

## How posting works
1. **Send to trial reels.** The trial editor builds the 3 trials and writes the caption (`DRAFTS/_work/trial_caption.txt`).
   Or click **Save trial reels (don't post)**: same three files, nothing is posted, and you can post or schedule them later.
2. **Confirm in chat.** The video editor shows you the files, hooks, caption and graduation setting, and asks: post now, schedule, or keep saved. It acts only after your **yes** in chat.
3. **Posting.** `post_trials.py post` uploads each trial, creates an Instagram REELS container with `trial_params.graduation_strategy` (`SS_PERFORMANCE` = auto-share to followers if it performs well, `MANUAL` = you share it in the app), waits for processing, publishes, and deletes the upload. It never posts the same trial twice.
4. **Links.** The review page shows the three Instagram links.

Limits: 100 API posts per 24h per account. There is no API call to graduate a trial; that happens automatically (`SS_PERFORMANCE`) or in the Instagram app.
