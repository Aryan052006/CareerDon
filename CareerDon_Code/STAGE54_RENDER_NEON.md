# CareerDON Stage 54 — restricted cloud review

Apply to your **personal repo** (CareerDon_Code). This is an isolated review deployment only, not the company integration or a public/student release. Local Django settings, demo records, and local PostgreSQL remain separate.

## 1. Apply the ZIP and verify locally

Download CareerDON_Stage54_Render_Neon.zip, then in PowerShell:

```powershell
cd "D:\myrepocareerdon\CareerDon\CareerDon_Code"
$py = "..\.venv\Scripts\python.exe"
& $py --version
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\CareerDON_Stage54_Render_Neon.zip" -DestinationPath "." -Force
& $py manage.py check
& $py manage.py test career_accounts.tests_staging54 --keepdb -v 2
& $py manage.py audit_career_release
```

Stop if any check fails. The ZIP contains only changed/new files. It does not contain the local .env, any database, or the full source project. Do not commit secrets, dumps or local review output.

## 2. Configure Neon (do not send credentials in chat)

In Neon, choose the dedicated review project/branch. The branch may be named production by default; it does not imply product approval. In Connect, select the database and role, turn **Connection pooling OFF**, and copy only the direct PostgreSQL connection URL (not the psql command). It should include sslmode=require and channel_binding=require. Use a freshly created, dedicated staging database; never select the company DB.

Before transferring, confirm the source licences permit restricted external/internal reviewer use of the occupational reference data and all four assessment banks. Review the local source registry metadata: it is transferred as-is, including source review notes/attribution fields; do not transfer sensitive or identifiable information in that metadata. The copy does not include accounts, submissions, skill profiles, plans, demo records, pilot invitations/authorizations, snapshots, or import/audit logs.

In the same PowerShell session:

```powershell
& $py -m pip install -r requirements-staging.txt
$secureUrl = Read-Host "Paste the direct Neon DATABASE_URL" -AsSecureString
$env:DATABASE_URL = [System.Net.NetworkCredential]::new("", $secureUrl).Password
Remove-Variable secureUrl
$env:CAREERDON_STAGING_TEST_ONLY = "yes"
$env:STAGING_ALLOWED_HOST = "careerdon-staging.onrender.com"
$env:SECRET_KEY = & $py -c "import secrets; print(secrets.token_urlsafe(64))"
$env:STAGING_GATE_PASSWORD = & $py -c "import secrets; print(secrets.token_urlsafe(32))"
& $py manage.py migrate --settings=config.settings_staging --noinput
```

The hostname above is a placeholder for local migration only. Render sets its actual hostname automatically. Verify migrations succeed on the empty Neon DB. Then, only after confirming the reference use scope and reviewing metadata:

```powershell
& $py manage.py copy_staging_reference --settings=config.settings --confirm-reference-only
& $py manage.py audit_career_release --settings=config.settings_staging
& $py manage.py check --deploy --settings=config.settings_staging
```

Expected: REFERENCE-ONLY COPY: PASS; STAGING TECHNICAL AUDIT: PASS. The copy streams a strict allowlist of reference/catalogue and bank tables directly over TLS, in one destination transaction, without a dump file. The source local transaction is read-only. The command refuses an existing nonempty destination and refuses mismatched migrations. Do not retry into a populated target; inspect errors and use a new, empty staging DB if necessary. The HSTS include-subdomains/preload Django warnings are expected for the temporary Render subdomain. Other errors/warnings need review.

Create a **new** staging-only admin (use a fictional username and a new strong password; leave email blank):

```powershell
& $py manage.py createsuperuser --settings=config.settings_staging
```

## 3. Push the patch to your personal GitHub repository

Check branch and status. This uses the file list included in the patch rather than staging every untracked local file:

```powershell
git branch --show-current
git status --short
$files = Get-Content ".\stage54_files.txt"
git add -- $files
git --no-pager diff --cached --stat
git --no-pager diff --cached --name-only
git commit -m "Stage 54: restricted Render and Neon review deployment"
git push origin main
```

If your personal deployment branch is not main, use its actual name. Check the staged names before commit. Do NOT push to the company repository or merge company main.

## 4. Render

Create a **Web Service**, connect your personal GitHub repo/branch, not the company repo, and select:

- Name: careerdon-staging (or any available name)
- Runtime: Python 3
- Branch: main (or your actual personal deployment branch)
- Root Directory: CareerDon_Code
- Region: Singapore if your Neon project is in Singapore
- Instance Type: Free for temporary review if available; paid tiers are optional
- Build Command: bash build_staging.sh
- Start Command: bash start_staging.sh
- Health Check Path: /healthz/
- Auto-Deploy: off initially if available

Render environment variables:

| Key | Value |
| --- | --- |
| PYTHON_VERSION | 3.12.10 |
| DJANGO_SETTINGS_MODULE | config.settings_staging |
| CAREERDON_STAGING_TEST_ONLY | yes |
| DATABASE_URL | Your direct Neon connection URL |
| SECRET_KEY | The generated staging secret |
| STAGING_GATE_PASSWORD | The generated independent review gate password |

RENDER_EXTERNAL_HOSTNAME is set by Render. Keep the three secret values private. The following commands copy each existing value to your clipboard, one at a time; paste each directly in its named Render secret field (not in chat, screenshots or Git):

```powershell
Set-Clipboard -Value $env:DATABASE_URL
# Paste as DATABASE_URL in Render, then:
Set-Clipboard -Value $env:SECRET_KEY
# Paste as SECRET_KEY in Render, then:
Set-Clipboard -Value $env:STAGING_GATE_PASSWORD
# Paste as STAGING_GATE_PASSWORD in Render, then:
Set-Clipboard -Value ""
```

Use the generated password to access the browser review gate; the username is **reviewer**. Then use the independent Django test account login or register a fictional user behind the gate. Never share the Django admin password with viewers. Share the review gate only privately with the team and invited reviewers; rotate it after review. Browser Basic authentication is cached, so use a fresh private/incognito window to test unauthenticated access.

Build runs collectstatic; start runs migrations and the pinned reference/bank audit before starting Gunicorn. A failed audit prevents a new service from starting. The /healthz/ path is unauthenticated and returns only a generic OK, not records or DB information.

## 5. Smoke test

1. Open the Render URL. Confirm reviewer prompt; incorrect/missing credentials must get 401. Correct credentials should show CareerDON login.
2. Register two fictional test users (no emails); confirm independent preferences and profiles. Complete the four assessments with invented answers; review descriptive results, browse careers, compare skills, select goals, generate report. Confirm deleting one assessment does not expose or alter the other account.
3. Sign in as staging admin to see counts, account status controls, source/bank metadata and Django catalogue edit pages. A normal user must receive 404 on direct admin workspace and /admin/ access. Legacy pilot/QA/demo and password recovery routes must be blocked. The interactive demonstration remains local-only; its admin-only local permissions have not changed.
4. Confirm CSS/JS loads and HTTPS is active. Check Render logs for errors; never share credentials or identifying data. Use test identities only; this is not authorization to collect real participant data, claim psychometric validation or launch publicly.
5. When review ends, delete test accounts/data according to team policy and suspend/delete the temporary deployment if no longer needed. Rotate credentials if exposed. Clear this local PowerShell session's staging environment variables when finished:

```powershell
Remove-Item Env:DATABASE_URL, Env:SECRET_KEY, Env:STAGING_GATE_PASSWORD, Env:CAREERDON_STAGING_TEST_ONLY, Env:STAGING_ALLOWED_HOST -ErrorAction SilentlyContinue
```

The original local .env and database are unchanged.

## Verification and known limitations

The actual uploaded source was inspected; Python compilation, shell syntax, strict Neon URL parsing, route allowlist alignment, and template conditional balance passed. Django/psycopg/WhiteNoise/Gunicorn could not be installed in the isolated creation environment and no real Neon or Render credentials were accessed. The included Django tests, actual migration/copy/audit, and browser tests must be run on the user's installation. This is a staging patch, not production clearance. The existing interest/skills recommendation and scoring methods are unchanged. Existing local QA artifacts remain local, and no company integration has been performed.

Reference documentation:
- https://render.com/docs/deploy-django
- https://render.com/docs/web-services
- https://render.com/docs/health-checks
- https://render.com/docs/python-version
- https://neon.com/docs/connect/connection-pooling
- https://neon.com/docs/connect/connect-securely
- https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/
