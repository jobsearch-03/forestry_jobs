# Daily job alerts (about 15 minutes to set up)

Every morning (08:00 India time) this checks for new entry-level wood-science roles, emails the new ones, and updates a page she can open on her phone.

1. **GitHub**: create a free account and a new *public* repository (e.g. `job-desk`). Upload everything from this folder. The workflow file must end up at `.github/workflows/daily.yml`; if the upload skips hidden folders, use Add file > Create new file, type that path, and paste the contents.
2. **Adzuna keys** (free): register at developer.adzuna.com and copy the App ID and App Key.
3. **Gmail app password**: in the sending Gmail account, turn on 2-Step Verification, then Google Account > Security > App passwords, and create one. Use this, not the normal password.
4. **Secrets**: repo Settings > Secrets and variables > Actions > Secrets. Add:
   - `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`
   - `GMAIL_USER` (sending address), `GMAIL_APP_PASSWORD`
   - `JSEARCH_API_KEY` (free, see below) and `JOOBLE_API_KEY` (optional)
   - `TO_EMAIL` (where alerts go; separate several with commas)
5. **Phone page**: Settings > Pages > deploy from branch `main`, folder `/docs`. Copy the page address. Then Settings > Secrets and variables > Actions > **Variables**, add `PAGE_URL` with that address.
6. **Test**: Actions tab > Daily job alerts > Run workflow. Check the email and the page. On her phone, open the page and use Add to Home Screen.

Tuning: edit `config.json` for keywords, countries, words to exclude, `rss_feeds` (any job-site RSS link) and `watch_pages` (e.g. `{"name": "ICFRE careers", "url": "..."}` to get an email when a government page changes).

## Where roles come from
- **Adzuna**: job listings across 8 countries (free key, step 2).
- **JSearch** (LinkedIn, Indeed, Glassdoor and company sites via Google for Jobs): at rapidapi.com subscribe to "JSearch" on the free Basic plan (200 requests a month), copy your key into `JSEARCH_API_KEY`. The script uses 5 a day, rotating through the queries in `config.json`.
- **Jooble** (optional, many portals in one): request a free key at jooble.org/api/about and add it as `JOOBLE_API_KEY`.
- **Company job boards**: in `config.json` add to `company_boards`, e.g. `{"name": "Company", "type": "greenhouse", "token": "abc"}`. If a company's careers link looks like `boards.greenhouse.io/abc` or `jobs.lever.co/abc`, the token is `abc` (type `greenhouse` or `lever`).
- **Any careers page**: add to `career_pages`, e.g. `{"name": "ICFRE", "url": "https://..."}`. It picks up links with relevant words. Pages that load jobs with JavaScript won't work here.
- **RSS**: paste any job-site RSS link into `rss_feeds`.
LinkedIn and Naukri don't offer a free public feed, so they are covered through JSearch and Jooble where those carry the listings. The Search tab also opens each portal directly.
