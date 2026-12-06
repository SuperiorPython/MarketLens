# Deploying MarketLens

Three free pieces: the web app on **Netlify**, the API on **Render**, the database on
**Supabase**. The hosted database is a slim copy (about 36 MB): everything except the raw
facts table (`fact_values`, 538 MB), which the website never reads.

> **Never run `python -m marketlens.db.migrate` against the hosted database from scratch.**
> Several migrations rebuild the metrics snapshot from `fact_values`, which is empty there,
> and would wipe it. Restoring the dump brings the migration history with it, so migrate
> does nothing. To publish new data, repeat step 1 and 2 with `--clean`.

## 1. Make the slim dump (on your machine, Docker running)

The dump is written inside the container, because PowerShell's `>` would corrupt a binary file.

```bash
docker compose exec db pg_dump -U marketlens -d marketlens --no-owner --no-privileges --exclude-table-data=fact_values -Fc -f /tmp/slim.dump
docker compose cp db:/tmp/slim.dump ./slim.dump
```

## 2. Create the Supabase project and restore

1. Create a project at supabase.com and note the database password.
2. Open **Connect** and copy the **Session pooler** connection string (IPv4-friendly, and it
   keeps one connection per client, which this app's driver expects). Do not use the
   transaction pooler (port 6543).
3. Restore, with the string in quotes and your password filled in:

```bash
docker compose cp ./slim.dump db:/tmp/slim.dump
docker compose exec db pg_restore --no-owner --no-privileges --clean --if-exists -d "POOLER_CONNECTION_STRING" /tmp/slim.dump
```

Messages about objects that do not exist yet are normal with `--clean --if-exists`. If
`pg_restore` complains about the server version, tell me the message.

Check it: in Supabase's SQL editor, `select count(*) from annual_metrics_latest;` should
return about 116,000.

## 3. Deploy the API on Render

1. Push the repo to GitHub, then in Render choose **New > Blueprint** and select it
   (it reads `render.yaml`).
2. When prompted, set `MARKETLENS_DATABASE_URL` (the same pooler string),
   `MARKETLENS_SEC_USER_AGENT` (a real contact email, because SEC sees it) and
   `MARKETLENS_CORS_ORIGINS` (your Netlify address, no trailing slash; several can be
   comma-separated).
3. After it deploys, open `https://<your-service>.onrender.com/health` and `/stats`.

The free plan sleeps after 15 minutes idle, so the first request after a quiet spell takes
about a minute.

### Check the proxy setting

The rate limiter needs each visitor's real address. Open `/health` from your own machine and
compare `client` with your public IP (search "what is my IP"). If it matches, leave
`MARKETLENS_TRUSTED_PROXY_HOPS` as is. If it shows a Render or Cloudflare address, raise or
lower the number until it matches. Then confirm a forged header does not change it:

```bash
curl -H "X-Forwarded-For: 1.2.3.4" https://<your-service>.onrender.com/health
```

`client` must still show your real IP.

## 4. Deploy the web app on Netlify

1. **Add new site > Import from Git**, pick the repo. `netlify.toml` supplies the build settings.
2. Under **Site configuration > Environment variables**, set `VITE_API_URL` to the Render
   address (no trailing slash), then redeploy: Vite bakes the value in at build time.
3. Put the Netlify address into `MARKETLENS_CORS_ORIGINS` on Render.

## 5. Keep the database awake

Supabase pauses free projects after a week of inactivity. `.github/workflows/keepalive.yml`
calls `/stats` every three days. Set the repository variable `API_URL` to the Render address.
GitHub switches off scheduled workflows in a repository with no activity for 60 days, so
check the Actions tab now and then. If Supabase does pause the project, use **Resume project**
in its dashboard.
