# mobile-ai-secure-backend

[![tests](https://github.com/shankarajan/mobile-ai-secure-backend/actions/workflows/tests.yml/badge.svg)](https://github.com/shankarajan/mobile-ai-secure-backend/actions/workflows/tests.yml)

A model key inside a mobile app is a public key. Anyone can unpack the app, copy it and spend your money. This is the small backend that belongs in between: it checks the app, checks the user, limits the cost, and only then calls the model.

It works with Gemini on Google Cloud, Azure OpenAI and Amazon Bedrock.

**Jump to:** [Start](#start) · [Architecture](#architecture) · [Do you need this?](#do-you-need-this) · [What it stops](#what-it-stops) · [Deploy](#deploy) · [Settings](#settings) · [Call it from an app](#call-it-from-an-app) · [Limits](#assumptions-and-limits) · [Vendor documentation](#vendor-documentation)

## Start

Requires Python 3.11 or later. The demo needs no cloud account.

```bash
git clone https://github.com/shankarajan/mobile-ai-secure-backend.git
cd mobile-ai-secure-backend
python -m examples.demo
```

```text
401  copied API call, not the app: app not verified
401  app, but not signed in: user not verified
400  app sends its own prompt: unknown template
200  normal request: (echo) Where is my order?
200  second request: (echo) Where is my order?
429  third in one minute: rate limit
```

## Architecture

![Workflow from a mobile app, through a hosted endpoint and its checks, to a cloud model](docs/architecture.svg)

```mermaid
sequenceDiagram
    participant App as Mobile app
    participant GW as This backend
    participant M as Cloud model
    App->>GW: App Check token, user token, template name, input
    GW->>GW: Is it the real app?
    GW->>GW: Is the user signed in?
    GW->>GW: Known template, sensible size?
    GW->>GW: Hold tokens from the daily budget
    GW->>M: Server prompt and user input
    M-->>GW: Answer and token count
    GW->>GW: Correct the budget, write the audit record
    GW-->>App: Answer only
```

The app sends the **name** of a prompt, never the prompt. You can change prompts without an app release, and nobody can read or replace them from the app.

## Do you need this?

| Your situation | Use |
|---|---|
| Only Gemini, and Firebase is fine | [Firebase AI Logic](https://firebase.google.com/docs/ai-logic). Google runs the proxy for you, and it supports App Check |
| Several models, business rules, or your own audit trail | This project, or an API gateway you already run |
| Many teams sharing models inside a company | A full AI gateway |

## What it stops

| Threat | Control | Where |
|---|---|---|
| Key copied out of the app | The app never has one | `models.py` |
| Scripts calling your endpoint | Firebase App Check token, checked for signature, issuer, project, app and expiry | `auth.py` |
| Anonymous use | User token from your identity provider | `auth.py` |
| One user running up the bill | Requests per minute and tokens per day. The highest possible cost is held before each call | `limits.py` |
| The app being used as a free chatbot | Prompt templates stay on the server | `core.py` |
| Provider details leaking in errors | The app gets a plain message only | `core.py` |
| Private text in logs | The audit record has no prompt, answer or user ID | `core.py` |

**What it does not stop:** prompt injection inside the user's text, harmful answers, or a real user on a real phone misusing the feature within the limits. Keep the provider's safety filters on. Do not give this endpoint tools that can change data.

## Deploy

An example for Cloud Run with Gemini. Replace every value in capitals.

```bash
gcloud run deploy mobile-ai --source . --region REGION --allow-unauthenticated \
  --max-instances 1 --service-account MODEL_CALLER@PROJECT.iam.gserviceaccount.com \
  --set-secrets AUDIT_KEY=mobile-ai-audit-key:latest \
  --set-env-vars MODEL_PROVIDER=gemini,MODEL=MODEL_NAME,GCP_PROJECT=PROJECT,GCP_REGION=REGION,FIREBASE_PROJECT_NUMBER=NUMBER,FIREBASE_APP_IDS=APP_ID,OIDC_ISSUER=https://securetoken.google.com/PROJECT,OIDC_AUDIENCE=PROJECT,OIDC_JWKS_URL=https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com
```

- `--allow-unauthenticated` is needed because phones have no Google Cloud identity. The backend does its own checks on every request.
- `--max-instances 1` matters. See [limits](#assumptions-and-limits).
- Give the service account only the right to call the model.

### Before you go live

- [ ] App Check is on for iOS and Android, and debug tokens are removed
- [ ] The service account or role can call the model and nothing else
- [ ] A billing alert exists at the provider
- [ ] Someone receives an alert when 401 or 429 responses jump
- [ ] Your privacy notice says text is sent to an AI model

## Settings

| Variable | Meaning |
|---|---|
| `MODEL_PROVIDER` | `gemini`, `azure`, `bedrock` or `echo` |
| `MODEL` | Model name, Azure deployment name or Bedrock model ID |
| `GCP_PROJECT`, `GCP_REGION` | For Gemini |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_KEY` | For Azure. Keep the key in a secret store |
| `AWS_REGION` | For Bedrock. Add `boto3` to `requirements.txt` |
| `FIREBASE_PROJECT_NUMBER`, `FIREBASE_APP_IDS` | Which apps may call. Separate IDs with commas |
| `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL` | Your identity provider. Any provider that signs with RS256 works |
| `AUDIT_KEY` | At least 16 random characters, used to hide user IDs in the audit record |
| `REQUESTS_PER_MINUTE`, `TOKENS_PER_DAY` | Per user. Defaults are 10 and 50,000 |
| `TEMPLATES` | Path to the prompt file |

## Call it from an app

```http
POST /v1/generate
X-Firebase-AppCheck: <token from the App Check SDK>
Authorization: Bearer <user token>
Content-Type: application/json

{"template": "support", "input": "Where is my order?"}
```

| Status | Meaning |
|---|---|
| 200 | `{"output": "..."}` |
| 400 | Unknown template, or bad input |
| 401 | App or user not verified |
| 413 | Request too large |
| 429 | Over a limit |
| 502 | The model did not answer |

## Assumptions and limits

- **Limits live in memory.** They reset on restart and do not cover several instances. To scale out, replace `Limits` with a version backed by Redis or Firestore. It has two methods.
- **A failed model call still counts** at its highest possible cost, because the provider may have charged for it.
- **App Check tokens can be reused** until they expire. For expensive actions, add [replay protection](https://firebase.google.com/docs/app-check/custom-resource-backend) with the Firebase Admin SDK.
- **Not tested against live services.** The tests cover the checks, limits, token rules and the Azure request format. The Gemini and Bedrock calls follow vendor documentation but have not been run against real accounts.
- Answers are not streamed.

## File tree

```text
mobile-ai-secure-backend/
├── gateway/
│   ├── app.py          the web endpoint and settings
│   ├── auth.py         checks app and user tokens
│   ├── core.py         the order of the checks
│   ├── limits.py       requests and tokens per user
│   └── models.py       Gemini, Azure OpenAI, Bedrock
├── examples/           demo and prompt templates
├── tests/
├── docs/architecture.svg
├── Dockerfile
└── requirements.txt
```

Run the tests with `python -m pip install pytest -r requirements.txt` and `python -m pytest`.

## Vendor documentation

| Topic | Source |
|---|---|
| App verification | [Verify App Check tokens from a custom backend](https://firebase.google.com/docs/app-check/custom-resource-backend) |
| Mobile AI security | [Firebase AI Logic security checklist](https://firebase.google.com/docs/ai-logic/security-checklist) |
| Hosting | [Cloud Run documentation](https://docs.cloud.google.com/run/docs) |
| Bedrock | [Converse API](https://docs.aws.amazon.com/bedrock/latest/userguide/conversation-inference.html) |

## Related projects

- [cloud-integration-guardrails](https://github.com/shankarajan/cloud-integration-guardrails): review every connection between your systems
- [agent-ops-guardrails](https://github.com/shankarajan/agent-ops-guardrails): approval before an AI agent acts

## Questions and contributions

Issues and pull requests are welcome. Please leave out keys, tokens and anything confidential. Report a security problem privately, as described in the [security policy](https://github.com/shankarajan/.github/blob/main/SECURITY.md). If this helped you, a star helps others find it.

## License and trademarks

[MIT](LICENSE). This is an independent project, not affiliated with or endorsed by any vendor named here. Product names are trademarks of their owners.
