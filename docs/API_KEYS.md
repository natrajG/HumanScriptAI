# HumanScriptAI: obtaining and installing API keys

For the operator of `https://humanscriptai.interviewassistant.in`. Researchers do **not** enter keys in their accounts. The public demo is a prerecorded example with simulated responses; it needs no credentials. Live features use real services.

## 1. Decide what to obtain

| Feature | What you need |
|---|---|
| Password reset email | SMTP credentials and a verified sender. Choose one provider, such as Resend or SendGrid. |
| Literature search | A monitored `CONTACT_EMAIL` and an [OpenAlex key](https://openalex.org/settings/api-key). Semantic Scholar uses a separate optional key. |
| Rewrite My Paper | OpenAI **or** Groq with model access, remaining provider capacity and eligible app quota. Both give more review options. |
| Thesis AI planning, source chat, drafting and review | Reachable Ollama models or a supported cloud model allowed by routing, project settings and quota. |
| Embedding documents for retrieval | Reachable Ollama embedding model or the OpenAI embedding fallback. Groq alone does not provide this fallback. |
| Google sign-in | Google OAuth **web client ID and secret**, not a Gemini key. |
| Paid checkout | Razorpay key ID and matching secret. No payment key needed for manual writing. |
| Manual writing, diagrams, local similarity, export and frozen packages | No additional vendor key. Local similarity compares selected files, not the web. |

Keep working credentials. Presence does not establish billing, model access, payment mode or validity. Do not purchase Turnitin, iThenticate, Copyleaks, Consensus MCP or image-generation keys for this release: those connectors are not enabled.

## 2. Where to put each value

1. Use the organization's provider account, enable MFA, and create separate production and development credentials. Set provider spending limits and usage alerts where available. Store each new secret in an approved password manager when it is shown.
2. For production, use an authorized Google Cloud account with access to the VM through IAP. In [Google Cloud Shell](https://shell.cloud.google.com/) or a terminal with the Google Cloud CLI, run:

   ```bash
   gcloud compute ssh hsai-prod --project=humanscriptai \
     --zone=asia-south1-a --tunnel-through-iap
   ```

3. On the VM, open the **existing** server file. Make a private rollback copy outside the application first:

   ```bash
   cd /srv/humanscriptai
   sudo test -s .env && sudo install -d -m 700 /root/hsai-config
   sudo install -m 600 .env "/root/hsai-config/env-$(date -u +%Y%m%dT%H%M%SZ)"
   sudoedit /srv/humanscriptai/.env
   ```

   Stop if any command fails. In the editor, search for the exact variable name, replace its value or add it once if absent. Replace placeholders below; do not paste the angle brackets. Use one line per variable. Single quotes protect literal `$` and `#` in Compose values. Save and close (nano: **Ctrl+O**, **Enter**, **Ctrl+X**).
4. For local Docker development only, edit `.env` next to `docker-compose.yml` in your checkout instead. Use `.env.example` as a template **only for a new installation**. The GCP deploy script preserves the existing VM `.env`; pushing a local change does not update it.
5. Never put secrets in Git, `.env.example`, frontend files, `NEXT_PUBLIC_*`, chat, screenshots or command arguments. Do not overwrite `JWT_SECRET`, `POSTGRES_PASSWORD`, `S3_ACCESS_KEY` or `S3_SECRET_KEY` during a provider update. These are internal infrastructure credentials, not keys to buy.

## 3. Obtain only the credentials you need

### Email: Resend SMTP

1. In [Resend Domains](https://resend.com/domains), add your sending domain, publish the requested DNS records and wait for verification.
2. In [API Keys](https://resend.com/api-keys), create a sending-only key for that domain, or reuse an authorized key already stored in the server `.env`.
3. Use the following settings. Keep the key definition **before** `SMTP_PASSWORD` so Docker Compose expands the reference. The username is literally `resend`. Do not duplicate existing entries.

   ```dotenv
   RESEND_API_KEY='<Resend sending key>'
   MAIL_FROM='<address on the verified domain>'
   SMTP_HOST=smtp.resend.com
   SMTP_PORT=587
   SMTP_USE_TLS=true
   SMTP_USER=resend
   SMTP_PASSWORD=${RESEND_API_KEY}
   ```

4. Apply section 4. The app reads `SMTP_PASSWORD`, not `RESEND_API_KEY` directly. `FEEDBACK_NOTIFY_EMAIL` is not used by password resets and does not enable feedback notifications. No SendGrid account is needed.
5. [Resend test addresses](https://resend.com/docs/dashboard/emails/send-test-emails) simulate delivery. SMTP acceptance is not proof of inbox delivery. For the final check, request a reset for a controlled registered account and confirm receipt. Never forward reset links.

See [Resend SMTP settings](https://resend.com/docs/send-with-smtp).

### Email alternative: SendGrid

1. Create an account at [SendGrid](https://app.sendgrid.com/). In **Settings → Sender Authentication**, authenticate your sending domain using the requested DNS records, or verify a single sender for testing.
2. Open [Settings → API Keys](https://app.sendgrid.com/settings/api_keys). Choose **Create API Key**, name it for this deployment, choose restricted access and grant **Mail Send**. Create and securely copy the key.
3. Set the following in the server `.env`. `apikey` is the literal username. Use your verified address.

   ```dotenv
   SMTP_HOST=smtp.sendgrid.net
   SMTP_PORT=587
   SMTP_USE_TLS=true
   SMTP_USER=apikey
   SMTP_PASSWORD='<SendGrid API key>'
   MAIL_FROM='<verified sender email>'
   ```

4. Another SMTP provider can supply its own host, username and password. Port 587 uses STARTTLS with the settings above; port 465 uses implicit TLS. See [SendGrid SMTP instructions](https://www.twilio.com/docs/sendgrid/for-developers/sending-email/integrating-with-the-smtp-api).

### Literature: OpenAlex

1. Sign in to [OpenAlex](https://openalex.org/), verify your email, and copy the key from [Settings → API key](https://openalex.org/settings/api-key).
2. Set `OPENALEX_API_KEY='<your key>'` in the server `.env`. Enter just the key, without `Bearer`. Set `CONTACT_EMAIL` to a monitored address. Apply section 4 to both API and worker.
3. In **Literature → Search**, select only OpenAlex and search a public topic. Check provider status. The backend uses [bearer authentication](https://help.openalex.org/api/authentication/) for searches and DOI lookups when Crossref cannot resolve a DOI. Without a key, OpenAlex requests use anonymous access with a shared budget.

### Literature: optional Semantic Scholar

1. Open [Semantic Scholar Academic Graph API](https://www.semanticscholar.org/product/api#api-key) and select **Request an API Key**.
2. Provide your organization, website, contact, intended use, endpoints and estimated volume as requested. Describe the actual hosted product and confirm its permitted use. Submit and wait for approval.
3. Save the issued key. Set the contact email independently, even while awaiting approval:

   ```dotenv
   CONTACT_EMAIL='<monitored research contact>'
   SEMANTIC_SCHOLAR_API_KEY='<approved key>'
   ```

4. When no provider list is supplied, the backend includes Semantic Scholar only when its key is set. Explicit provider selections still work independently. Crossref, arXiv and PubMed do not need separate keys here. Library-only search avoids index calls, not necessarily AI processing.
5. After applying section 4, open **Literature → Search** and select **Semantic Scholar** explicitly. Try a public search with a year range and check the returned titles and years. The app sends the key in `x-api-key` to the paper search endpoint only. HTTP 429 means the service is rate-limiting requests. Wait before retrying; results from another selected provider do not prove Semantic Scholar succeeded.

### OpenAI

1. Sign in to the [API platform](https://platform.openai.com/), select your organization and create or select a production project. Set up API billing separately from ChatGPT subscriptions.
2. Open [API keys](https://platform.openai.com/api-keys), select **Create new secret key**, choose the project, name the key and grant the required model permissions (chat completions and, if approved, embeddings). Create and save the secret.
3. Set `OPENAI_API_KEY='<project key>'`. Check that the project's available models include the configured tiers in `backend/app/core/config.py`.
4. **Privacy:** if local embedding fails, the embedding service can send text to OpenAI when this key is configured, independently of `LLM_ROUTING_POLICY`. For strictly local processing, omit this key, ensure local embeddings work, disable other external processing and use library-only search. A routing flag alone is not an outbound-data control.

### Groq

1. Sign in to [Groq Console](https://console.groq.com/keys), choose the correct organization/project, select **Create API Key**, name it and save it.
2. Check [available models](https://console.groq.com/docs/models) and choose an enabled compatible text model. The example model in `.env.example` is not a guarantee of access.
3. Set all three values:

   ```dotenv
   GROQ_LLM_API_KEY='<Groq key>'
   GROQ_LLM_BASE_URL=https://api.groq.com/openai/v1
   GROQ_LLM_MODEL='<enabled model ID>'
   ```

4. For rewriting, `LLM_PROVIDER=openai` prefers OpenAI for drafting; `LLM_PROVIDER=groq` reverses the order. `LLM_ROUTING_POLICY=local_only` disables paid rewriting. Use `local_first` only if external processing is approved. Leave `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL` blank for normal named-provider routing. Do not change existing overrides blindly.

### Other optional writing providers

These are **not** substitutes for OpenAI/Groq in Rewrite My Paper. Confirm the model IDs configured by the backend are still available before paying for access.

1. **Anthropic:** open [Claude Console](https://console.anthropic.com/settings/keys), select a workspace, configure billing, create a named key and set `ANTHROPIC_API_KEY='<key>'`.
2. **Gemini:** open [Google AI Studio](https://aistudio.google.com/apikey), choose **Create API key**, select the intended project, restrict it to the appropriate API and set `GEMINI_API_KEY='<key>'`.
3. **OpenAI-compatible service:** obtain the trusted provider's API base URL, model ID and access token from its deployment console. Set `COMPAT_BASE_URL`, `COMPAT_MODEL` and `COMPAT_API_KEY` together. Never reuse another vendor's secret.
4. **Ollama:** no vendor key. Configure `OLLAMA_BASE_URL` for a trusted reachable service and install the configured light, standard, heavy and embedding models there. Do not expose an unauthenticated model endpoint publicly.

### Google sign-in

1. Open [Google Cloud Console](https://console.cloud.google.com/), choose the application project and open **Google Auth Platform**. Complete **Branding**, **Audience** and **Data Access** for basic identity, profile and email. If testing, add the intended test users.
2. Open [Clients](https://console.cloud.google.com/auth/clients), choose **Create client → Web application** and name it. Use these exact production values:

   - Authorized JavaScript origin: `https://humanscriptai.interviewassistant.in`
   - Authorized redirect URI: `https://humanscriptai.interviewassistant.in/api/v1/auth/google/callback`

3. Create the client. Store the client ID and secret securely. Set `GOOGLE_CLIENT_ID='<client ID>'` and `GOOGLE_CLIENT_SECRET='<client secret>'` on separate lines. The GCP Compose override sets the live callback and app URL. The browser page `/google/callback` is **not** the redirect URI to register.
4. Publish the consent configuration and complete verification if Google requires it. For local testing use a separate client with origin `http://localhost:8580` and redirect `http://localhost:8580/api/v1/auth/google/callback`.

### Razorpay

1. Open the [Razorpay Dashboard](https://dashboard.razorpay.com/). Complete business activation and website verification for live payments.
2. Start in **Test Mode** on a non-production deployment. Under **Account & Settings → Websites & API keys**, choose **Generate Key**. Save both the ID and secret. See the [official key guide](https://razorpay.com/docs/payments/dashboard/account-settings/api-keys/).
3. Set `RAZORPAY_KEY_ID='<key ID>'` and `RAZORPAY_KEY_SECRET='<matching secret>'` on separate lines. Never mix modes. Verify test checkout, cancellation and plan activation without charging a real card.
4. After approval, generate a separate **Live Mode** pair for the production `.env`. Do not put test keys on the live site or rotate an active pair during checkout. Only the public ID belongs in checkout; never expose the secret.

## 4. Apply and verify

Schedule a quiet period and let active jobs finish. Recreating the API can briefly interrupt requests and runs pending migrations. Use the deployed release and a current backup. From `/srv/humanscriptai` on the VM, run each command in order and stop on failure:

```bash
sudo chmod 600 .env
sudo docker compose -f docker-compose.yml -f docker-compose.gcp.yml config --quiet
sudo docker compose -f docker-compose.yml -f docker-compose.gcp.yml up -d --no-build --no-deps --force-recreate api worker
sudo docker compose -f docker-compose.yml -f docker-compose.gcp.yml ps api worker
```

Wait for a healthy API and a running worker. Reload Nginx so it resolves the recreated API, then check the public endpoints:

```bash
sudo docker compose -f docker-compose.yml -f docker-compose.gcp.yml exec -T nginx nginx -s reload
curl -fsS https://humanscriptai.interviewassistant.in/health/ready
curl -fsS https://humanscriptai.interviewassistant.in/api/v1/auth/providers
```

For local Compose omit `-f docker-compose.gcp.yml` and use `http://localhost:8580`. A simple restart does not reread changed environment values. Do not use plain `docker compose config` or share environment dumps: they can print secrets.

Readiness checks the database and Redis, **not** vendor accounts. Test each changed service separately using fictional, non-sensitive material:

| Service | Check |
|---|---|
| SMTP | Request a password reset for a controlled account. Confirm actual inbox delivery and the correct site link. |
| Literature | Search a public topic with each configured provider selected individually. Inspect provider status, not just combined results. |
| AI | Check Settings and run a small approved project task or rewrite. Confirm the actual provider in usage logs. Paid calls may incur fees. |
| Google | Confirm Google is enabled, then complete sign-in in a private browser window. |
| Razorpay | Verify the mode in the merchant dashboard. Exercise test payments only in staging. |

If a key fails, check its project, permissions, billing, limits and model availability. For a configuration rollback, restore the saved `.env` from `/root/hsai-config` with `sudo install -m 600 /root/hsai-config/ACTUAL_BACKUP_NAME /srv/humanscriptai/.env`, then repeat section 4. A revoked key cannot be restored this way. Retire old credentials and remove obsolete private backups according to your retention policy.
