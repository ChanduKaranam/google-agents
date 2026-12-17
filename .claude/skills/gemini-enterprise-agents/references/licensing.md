# Gemini Enterprise licensing: subscriptions, distribution, assignment

Read 2026-10-27 from Google's docs (pages last updated 2026-10-26 UTC), plus field facts
marked **(measured)** from live projects. Items marked **[summary]** came from a
tool-extracted summary, not page text: right in substance, re-check wording before quoting.

Sources:
- https://docs.cloud.google.com/gemini/enterprise/docs/licenses (the main page, read in full)
- https://docs.cloud.google.com/gemini/enterprise/docs/licenses-faqs
- https://docs.cloud.google.com/gemini/enterprise/docs/editions
- https://docs.cloud.google.com/gemini/enterprise/docs/quotas-and-overages
- https://docs.cloud.google.com/gemini/enterprise/docs/locations
- https://docs.cloud.google.com/gemini/enterprise/docs/access-control
- https://docs.cloud.google.com/gemini/enterprise/docs/before-you-begin
- https://docs.cloud.google.com/gemini/enterprise/docs/configure-identity-provider
- https://docs.cloud.google.com/gemini/enterprise/docs/create-app
- https://docs.cloud.google.com/gemini/enterprise/docs/view-costs
- REST: https://docs.cloud.google.com/gemini/enterprise/docs/reference/rest (UserLicense,
  userStores.batchUpdateUserLicenses, userStores.userLicenses.list, licenseConfigs,
  billingAccounts.billingAccountLicenseConfigs)

Business edition is NOT covered by these docs: it is SaaS at business.gemini.google with
its own help center (support.google.com/g), no Cloud console, no project IAM.

## The model: procure → distribute → assign

| Stage | Lives on | Object | Who can do it |
|---|---|---|---|
| **Procure** a subscription | Cloud **billing account** | `billingAccountLicenseConfigs` | Billing Account Administrator |
| **Distribute** seats to a project + location | project + `global`/`us`/`eu` | `licenseConfigs` | Billing Account Administrator **and** Gemini Enterprise Admin on the project |
| **Assign** a seat to a person | project's `default_user_store` | `userLicenses` | Gemini Enterprise Admin (or Discovery Engine Editor) |

- "Subscriptions are specific to a billing account." One subscription is a pool usable by
  any project on that billing account, **including projects in a different organization**.
- "Licenses are specific to a Google Cloud project and a location." A user licensed in
  project A / `global` has nothing in project B, or in `us` of the same project.
- Terms: monthly or yearly, optional auto-renew. LicenseConfig `subscriptionTerm` enum:
  `SUBSCRIPTION_TERM_ONE_MONTH`, `_ONE_YEAR`, `_THREE_YEARS`, `_CUSTOM` (needs `endDate`).

## A user needs BOTH a licence and an IAM role

1. A licence in the project + location of the app they open.
2. **`roles/discoveryengine.agentspaceUser`**, console title **Gemini Enterprise User**.
   NOT `roles/discoveryengine.user` ("Discovery Engine User"), which is a different,
   data-plane role. This mix-up has been made before (corrected 2026-08-18).
3. For a custom agent: the agent shared with them (`sharingConfig`).
4. With a third-party IdP (Workforce Identity Federation): the role granted to the
   workforce-pool principal, and `google.subject` mapped to the lowercase email.
   **Licence assignment is case-sensitive.**

Per-app access instead of whole-project: `roles/discoveryengine.agentspaceRestrictedUser`
at project level, plus Gemini Enterprise User on each app. Restricted User alone grants
no app access [summary].

## Subscription states

| State (`state` enum) | Meaning |
|---|---|
| `NOT_STARTED` | Bought, not active yet. **You CAN distribute and assign**; users get access only once Active. |
| `ACTIVE` | Licensed users have access. |
| `DEACTIVATING` | Early termination (subscription migration, billing problem): one-week (7-day) grace period, then Expired. |
| `EXPIRED` | Users can't sign in. Move them to an active subscription (below). |
| `WITHDRAWN` | In the enum; not described in the prose. |

## Console paths

Gemini Enterprise console: `console.cloud.google.com/gemini-enterprise`.

- **Buy (Standard/Plus):** Manage subscriptions → Create subscription → Subscribe on the
  edition → billing account, name, number of licences → period → optional auto-renew →
  Distribution details: project + Location type → Create → Confirm.
- **View:** Manage subscriptions → pick billing account → click the subscription name.
- **Distribute:** Manage subscriptions → billing account → subscription → **Distribute
  License** → project (enable Discovery Engine API if prompted) → **Region** → count →
  repeat per project/location → Submit → Confirm. The console can't distribute to several
  projects in one submit; add one row per project.
- **Reclaim unassigned seats:** same dialog → lower the count, or hover the row → Delete →
  Submit → Confirm. **Once per calendar day.** Only unassigned seats can be reclaimed.
- **Assign manually:** Manage users (`/gemini-enterprise/user-license`) → pick
  Multi-region → Add users → emails (exactly the address they sign in with) → subscription
  → Submit.
- **Automatic assignment:** Manage users → Multi-region → **Assign licenses automatically**
  → pick the subscription.
- **Move users off an expired subscription:** automatically: in that same automatic panel
  tick **Automatically update expired license**; manually: select users → Assign different
  license → pick subscription → Submit.
- **Unassign:** Manage users → Multi-region → select → **Unassign license** (keeps the
  user record) or **Unassign and delete license** (also removes the user from the project)
  → Confirm. Access ends immediately.
- **Export:** Manage users → Export all users. Up to 1,000,000 rows, up to 2.5 min. CSV
  columns: `user_principal, license_config, assignment_time, last_login_time,
  license_assignment_state`. The on-screen table has no sort or filter.

## Choosing the Region (location) when distributing

- Options: `global`, `us`, `eu`. In-country `ca`, `in`, `asia-northeast1`, `sg`,
  `europe-west2` are "GA with allowlist" (contact the account team).
- Google: "If you don't have compliance or regulatory reasons to locate your data in the US
  or EU multi-regions, Google recommends that you choose the global multi-region."
- `global`-only features: grounding with Google Search, dynamic facets, video generation.
  CMEK is the reverse: **not** available in `global` (needs `us`/`eu`).
- **Distribute to the location of the app** (`create-app` lets you pick the app's
  multi-region; default `global`). The docs never state a mismatch error; they only say
  licences are per project + location. Treat a mismatch as "users have no licence".
- Changing location later = reclaim (once per day) and distribute again.

## Automatic assignment: what it does and doesn't do

- "Each time a user without a manually-assigned license signs in, Gemini Enterprise
  automatically assigns them a license from this subscription. If no licenses remain …
  users [get] a message notifying them that they don't have access."
- The trigger is a user's first access to the Gemini Enterprise or Gemini Notebook
  Enterprise interface.
- **No group or domain scoping is documented.** The only gate is who can reach the app
  (IAM). If something else (an onboarding system) assigns seats deliberately, leave
  automatic assignment off, or it will hand seats to every account that wanders in.

## REST

Hosts are location-prefixed: `https://{global|us|eu}-discoveryengine.googleapis.com`
(global also works without the prefix). **Watch the version and header per call: they
differ.**

```bash
TOKEN=$(gcloud auth print-access-token)

# Subscriptions on a billing account (v1alpha, bare host, header = project NUMBER)
curl -H "Authorization: Bearer $TOKEN" -H "X-Goog-User-Project: PROJECT_NUMBER" \
  "https://discoveryengine.googleapis.com/v1alpha/billingAccounts/BILLING_ACCOUNT_ID/billingAccountLicenseConfigs"
# -> billingAccountLicenseConfigs[]: name, licenseCount, licenseConfigDistributions
#    {"projects/N/locations/global/licenseConfigs/ID": count}, subscriptionTier,
#    subscriptionTerm, startDate, endDate, state, subscriptionDisplayName, geminiBundle

# Distribute (v1alpha, header = project NUMBER). Omit licenseConfigId to create a NEW
# license config; include it to change an existing one.
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "X-Goog-User-Project: PROJECT_NUMBER" \
  "https://global-discoveryengine.googleapis.com/v1alpha/billingAccounts/BILLING_ACCOUNT_ID/billingAccountLicenseConfigs/BA_LICENSE_CONFIG_ID:distributeLicenseConfig" \
  -d '{"projectNumber":"PROJECT_NUMBER","location":"global","licenseCount":100,"licenseConfigId":"OPTIONAL"}'

# Reclaim (v1alpha). Once per day; only unassigned seats.
curl -X POST ... ":retractLicenseConfig" \
  -d '{"licenseConfig":"projects/PROJECT_NUMBER/locations/global/licenseConfigs/ID","licenseCount":10}'

# Assign (v1, header = project ID). updateMask is a comma-separated STRING inside inlineSource.
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "X-Goog-User-Project: PROJECT_ID" \
  "https://global-discoveryengine.googleapis.com/v1/projects/PROJECT_ID/locations/global/userStores/default_user_store:batchUpdateUserLicenses" \
  -d '{"inlineSource":{"userLicenses":[{"userPrincipal":"a@example.edu",
        "licenseConfig":"projects/PROJECT_NUMBER/locations/global/licenseConfigs/ID"}],
       "updateMask":"userPrincipal,licenseConfig"},
       "deleteUnassignedUserLicenses":false}'

# Unassign: same call, entries carry only userPrincipal, and
#   "deleteUnassignedUserLicenses": true  (false would leave them in an unassigned state)

# List (v1). filter: licenseAssignmentState = ASSIGNED | NO_LICENSE | NO_LICENSE_ATTEMPTED_LOGIN,
# or userPrincipal = x; orderBy userPrincipal [desc]; pageSize max 1000.
curl -H "Authorization: Bearer $TOKEN" -H "X-Goog-User-Project: PROJECT_ID" \
  "https://global-discoveryengine.googleapis.com/v1/projects/PROJECT_ID/locations/global/userStores/default_user_store/userLicenses?filter=licenseAssignmentState%20%3D%20ASSIGNED"
```

`licenseConfigs.create` exists but is "Intended only for NotebookLM licenses or Gemini
Enterprise free-trial licenses." Paid seats arrive by distribution, never by create.

**UserLicense fields:** `userPrincipal` (immutable), `userProfile`, `licenseConfig`,
`licenseAssignmentState`, `createTime`, `updateTime`, `lastLoginTime` (empty = never
signed in). **States:** `ASSIGNED`, `NO_LICENSE`, `NO_LICENSE_ATTEMPTED_LOGIN` (tried to
sign in with no seat available), `BLOCKED`; `UNASSIGNED` is deprecated (reads as
`NO_LICENSE`).

**LicenseConfig fields:** `licenseCount`, `subscriptionTier`, `subscriptionTerm`, `state`,
`startDate`, `endDate`, `autoRenew`, `freeTrial`, `geminiBundle`, `earlyTerminated`,
`earlyTerminationDate`, `lastUserUpdateTime` [summary].

**Measured (2026-08-12/18):** a free-trial project's config is named
`projects/NUMBER/locations/global/licenseConfigs/free_trial_gemini`. The `v1alpha`
`batchUpdateUserLicenses` path also works.

## Roles and permissions

| Need | Role |
|---|---|
| Buy, view, edit, distribute or reclaim subscriptions | **Billing Account Administrator** (`roles/billing.admin`) on the billing account, plus Service Usage Consumer |
| Distribute into a project | the above **plus** Gemini Enterprise Admin (`roles/discoveryengine.agentspaceAdmin`) on the project |
| Assign/unassign/list user licences | Gemini Enterprise Admin, or Discovery Engine Editor (`roles/discoveryengine.editor`) |
| End user | Gemini Enterprise User (`roles/discoveryengine.agentspaceUser`) |
| See Usage & Spending → Billing tab | Gemini Enterprise Admin + Billing Account Viewer or Administrator |

Other predefined roles: Gemini Enterprise Viewer (`agentspaceViewer`), Discovery Engine
Viewer (`viewer`), Restricted User (above).

Custom-role alternative to Billing Account Administrator for licensing (verbatim list):
`discoveryengine.billingAccountLicenseConfigs.{distribute,get,list,retract}`,
`discoveryengine.licenseConfigs.{create,get,list,update}`,
`discoveryengine.projects.{get,provision,reportConsentChange}`,
`discoveryengine.userStores.{batchUpdateUserLicenses,listUserLicenses}`,
`consumerprocurement.orders.get`,
`consumerprocurement.licensePools.{assign,unassign,enumerateLicensedUsers}`,
`resourcemanager.projects.{get,list}`, `serviceusage.services.{get,list}`.

The Discovery Engine **service agent** needs `roles/discoveryengine.serviceAgent`, or app
creation fails with "Internal error encountered (Code 13)" [summary]. **Measured:**
`gcloud beta services identity create --service=discoveryengine.googleapis.com` grants it
automatically.

## Limits and rules

- **Console buy/change caps:** self-serve (online) and resold billing accounts max **25
  seats**; invoiced (offline) max **1,000**. Beyond that, a sales/offline order, which
  "you can't modify or manage … directly within the Google Cloud console".
- **No mid-term reductions:** "you can't reduce the license count during an active
  subscription term", only at term end or renewal. You can't rename a subscription.
- **Reclaim** once per day; only unassigned seats.
- **Access timing:** immediate after assignment; a previously blocked user "within 30
  minutes".
- **Cancel** = turn off auto-renew; access lasts to term end.
- **Free trials** aren't eligible for overages.
- **Quotas** are pooled per project + location per edition, reset daily at midnight PT
  (AI developer tools: weekly). Standard per user per day: 160 assistant, 5 images, 2
  video, 3 Deep Research, 30 GiB storage. Plus: 200 / 10 / 3 / 10 / 75 GiB. EDU: 40 / 2 /
  1 / 1 / 5 GiB. EDU Pro: 200 / 10 / 3 / 10 / 50 GiB. A single user's quota multiplier
  defaults to 10 (Usage & Spending → Usage).
- **Editions** (editions page): Business 1–500 users; Standard and Plus 1+; Pay-as-you-go
  needs an invoiced billing account with an active monthly invoice; Frontline needs 150+
  Standard/Plus users and can only use agents an admin provisioned. "Use your own
  full-code agents built outside of Gemini Enterprise" (ADK/A2A) is in every edition,
  Frontline limited. Prices are not on these pages.

## Field-measured gotchas

- **Manage subscriptions "Only Billing Account Administrator is allowed"** as project
  Owner: project roles never reach the billing account. With a **reseller sub-account**
  ("Subaccount of …"), the reseller usually holds the only Billing Account Administrator
  role, so only they can grant it. Billing Account **User** is not enough.
- **Manage subscriptions dropdown empty**, no error: the signed-in account has no role on
  any billing account.
- **Manage users shows "Welcome… Start 30-day free trial"**: the project has no
  subscription distributed to it (often the Discovery Engine API was never even enabled).
  Clicking it starts a trial in that project, which is a different pool from a paid
  subscription.
- **A licence can be ASSIGNED to an address with no Google account.** The licence API
  doesn't check; only the IAM grant fails ("User X does not exist"). A green licence
  response is not proof the person exists, and a phantom licence still burns a seat.
- `lastLoginTime` absent = never signed in: the usual reason "they can't use it" despite
  an ASSIGNED licence.
- Distribution fails if the Discovery Engine API is off in the target project.
- "Not enough licenses remaining" = reclaiming more than are unassigned. "The quantity
  exceeds the maximum limit of seats" = the 25 / 1,000 console cap. "404 License config
  not found" = wrong region or wrong licence-config ID.
- **Switching identity provider** gives every user a new ID: they lose chat history, and
  licences and roles tied to the old principal don't carry over. Ingestion data stores must
  be recreated [summary].
