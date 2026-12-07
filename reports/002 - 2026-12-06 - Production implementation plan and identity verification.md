# Task 002 — Production implementation plan and identity verification

Date: 2026-12-06 (Asia/Bangkok)

## Outcome and scope

Next.js can implement the website's HTTP backend. NestJS is optional. For this production ticketing system, the recommended reference design remains **Next.js for the web application, a modular NestJS booking core, and separate webhook and worker processes**. This choice is about independent deployments, workload isolation and clear domain boundaries; it is not a claim that NestJS handles more users than Next.js.

This plan adds a registration journey that verifies a valid Vietnamese identity card or supported passport with an eKYC provider. Complete verification before a high-demand sale. A locally recorded verification decision, rather than another live eKYC request, controls booking eligibility.

The target is one million simultaneous visitors competing for approximately 10,000 assigned seats in Vietnam. One million visitors are queued at the edge; they do not all receive simultaneous access to reservation writes. Capacity remains unproven until agreed load and failure tests pass.

This task produces a plan and an explainer. It does not implement authentication, collect real identity documents, integrate a provider, deploy infrastructure or run a capacity benchmark.

## 1. Next.js backend versus NestJS

### What Next.js can do

Route Handlers can receive HTTP requests, validate sessions, call a database, implement booking endpoints and receive webhooks. Next.js can also be self-hosted. Host-specific function timeouts and storage limitations are deployment constraints; they are not universal restrictions on every Next.js application. [Next.js backend guide](https://nextjs.org/docs/app/guides/backend-for-frontend), [self-hosting guide](https://nextjs.org/docs/app/guides/self-hosting).

Correct seat allocation comes from transactions, constraints, request deduplication and admission control. Either framework must implement those rules. Neither framework supplies million-user capacity or prevents overselling by itself.

### Why retain NestJS as the reference choice

| Concern | Next.js Route Handlers with workers | Next.js plus NestJS core |
| --- | --- | --- |
| Development simplicity | Fewer HTTP application frameworks; a good fit for a team strongest in Next.js. | More setup, contracts and deployment units. |
| Domain organization | Put business logic in framework-independent modules; keep route files thin. The team defines the conventions. | Nest modules and dependency injection provide conventions across identity, inventory, orders, payments and ticketing. |
| Runtime isolation | Achievable by deploying the Next.js API separately and running independent workers. A single shared web process couples resource use and releases. | Dedicated API, webhook and worker entry points make this split explicit. |
| Background processing | Requires a durable queue and worker runtime outside the request lifecycle. | Also requires a durable queue; standalone Nest application contexts can reuse the same modules. |
| Scale and correctness | Depends on infrastructure and database design. | Depends on the same infrastructure and database design. |
| Later mobile or organizer clients | Expose stable HTTP contracts rather than relying on browser-specific actions. | The booking API naturally serves several clients. |

Nest modules encapsulate providers and expose explicit imports/exports; a standalone application context can run without an HTTP listener. These are useful organizational tools, not performance benchmarks. [Nest modules](https://docs.nestjs.com/modules), [standalone applications](https://docs.nestjs.com/standalone-applications).

**Decision:** retain Next.js plus NestJS for the reference implementation because the requested scope includes contested inventory, asynchronous payments, identity review, document generation, support and venue scanning. Keep one modular transactional core rather than splitting inventory, orders and payments into independent microservices.

**Valid simplification:** if the implementing team is substantially more experienced in Next.js, replace the Nest HTTP adapters with Next.js Route Handlers. Keep the domain package, database invariants, isolated callback capacity, durable queues and worker processes. A small team can choose this without compromising the model. This alternative reduces framework variety; it does not remove operational responsibilities.

## 2. Registration and identity verification

### Product policy proposed for the first release

- Anyone can browse public event pages without uploading identification.
- Registration starts with contact verification. The account stays `ONBOARDING` until identity verification completes; it cannot join a protected sale or hold seats.
- Accept valid supported CCCD/thẻ căn cước and passports. Confirm Vietnamese and foreign passport coverage with the selected provider before promising support.
- Verify the purchaser. Buying several tickets does not automatically require identification for every attendee. Name-bound attendance and transfers need a separate event policy.
- Use one verified identity subject for the per-event purchaser limit; four tickets is the current prototype policy, subject to organizer approval.
- Do not repeat document capture at every purchase. Reverification is triggered by an expired/revoked assurance result or a defined account recovery/risk event.
- Document verification is a proposed anti-abuse product requirement. This review does not establish that concert-ticket registration is legally required to collect identity documents.

### User journey and required screens

| Step | User experience and server behavior |
| --- | --- |
| 1. Contact | Enter phone number; send and verify OTP with expiry, resend cooldown, attempt limits and anti-abuse controls. Offer an appropriate international-number path if foreign buyers are supported. |
| 2. Account access | Create a provisional account and secure session. Offer passkey enrollment; protect subsequent sensitive changes and recovery with step-up authentication. OTP proves control of a number, not legal identity. |
| 3. Explanation and consent | Explain why verification is required, what is collected, which provider processes it, retention and support options. Record the notice/consent versions and timestamp; keep marketing consent separate. |
| 4. Document choice | Select CCCD/thẻ căn cước or passport and issuing country. Show supported documents and expiry requirements. |
| 5. Capture | Capture the card sides or passport photo page required by the provider. Provide glare/blur guidance and a secure phone handoff for desktop users. Do not put documents in a public upload bucket. |
| 6. Person check | Run the provider's liveness and face-to-document comparison. OCR alone only reads text; it does not establish that the registrant owns the document. |
| 7. Processing | Show resumable progress. The backend verifies the provider result and records a decision. Closing the tab must not create a second independent verification. |
| 8. Result | Approved: show masked document details and booking eligibility. Retry: show actionable capture guidance. Review: show case reference and status. Rejected: provide an appeal/support route without exposing fraud signals. |
| 9. Account security | Show verification status, contact settings, active sessions and recovery options. An ordinary profile edit must not replace verified identity fields. |

Include camera permission denied, unsupported device, expired document, provider timeout, duplicate identity, canceled session, low-confidence result and manual-review states. Use the existing Nhịp colors and typography. Keep legal names separate from editable display names. Support Vietnamese names and accessible instructions; assess a documented assisted alternative for users unable to complete automated capture.

### Integration design

1. An authenticated request creates a verification attempt bound to the provisional account, purpose, provider and expiry. Apply per-account, device and network limits plus a global spending limit.
2. The backend creates a short-lived vendor capture session. Prefer provider-hosted capture or a supported SDK that sends images to the provider without retaining copies in the ticketing application. Confirm the vendor's actual data path during integration.
3. The browser receives only limited, session-scoped credentials. Vendor secrets and durable API keys remain server-side.
4. An asynchronous result reaches a dedicated callback route. Validate its authenticity using the provider's documented mechanism, bind it to the account/session and deduplicate it. Keep only necessary canonical result fields in the inbox; do not persist unnecessary images or full OCR payloads. If callbacks are unavailable or unreliable, reconcile through authenticated server-side result retrieval.
5. Never accept a browser `verified=true`, a successful return URL or raw OCR fields as proof. Compare a server-retrieved result with the recorded attempt and policy version.
6. Apply the decision and unique identity link in one database transaction. Concurrent approvals for the same identity must not create two active identity claims.
7. Publish notifications through the transactional outbox. Retry delivery without changing the already recorded decision.
8. A booking request checks authoritative local eligibility. A later eKYC outage pauses new verification; already verified buyers can continue subject to valid local status.

Suggested verification states are `NOT_STARTED`, `IN_PROGRESS`, `PENDING_PROVIDER`, `NEEDS_RETRY`, `MANUAL_REVIEW`, `VERIFIED`, `REJECTED`, `EXPIRED` and `REVOKED`. Rejected attempts may be appealed or restarted only under policy. Transport retries do not create a fresh identity claim. Stale results cannot overwrite a newer decision or revocation.

### Provider selection

Shortlist FPT AI eKYC and VNPT eKYC for a proof of integration. FPT documents OCR, document checks, face matching and liveness, with web SDK support for Vietnamese documents and passport capture. VNPT describes document extraction, face checks and additional chip-based verification options. These descriptions establish candidates, not the service commitments required for this launch. [FPT capabilities](https://docs-vision.fpt.ai/ekyc/i-introduction/gioi-thieu/), [FPT web SDK](https://ekyc-sdk.fpt.ai/), [VNPT eKYC](https://vnptai.io/ekyc/vi).

Score candidates on supported document countries/versions, mobile browsers, accessibility, false rejection and fraud tests, callbacks/result retrieval, data location, retention/deletion, subprocessors, incident support, price and contracted throughput. Use an `IdentityVerificationProvider` adapter so the booking domain does not depend on vendor payloads.

Do not assume ordinary OCR includes direct population-register access. C06/VNeID/NFC options require separate eligibility, contracts, supported devices and technical verification. Never request a user's VNeID password. Do not build an in-house document-forgery or biometric model for the first release.

### Identity uniqueness and minimal data

Store a random internal identity-subject ID, provider attempt/result reference, status, verification time, assurance method, policy version, document type/country, masked suffix and expiry where needed. Store verified legal name or age eligibility only where the event policy needs it. Do not collect unrelated address, gender or other OCR output merely because the provider returns it.

For exact-document deduplication, use a versioned, server-keyed HMAC of a canonical issuing-country/document-type/document-number tuple, protected by a unique constraint. A plain hash of a predictable identification number is insufficient. Protect HMAC keys separately and design rotation and matching across key versions. These identifiers remain personal data; hashing does not make them anonymous.

Exact-document matching cannot reliably detect one person using a passport and identity card, a renewed passport, or a different issuing-country document. Prefer a lawfully obtained stable provider/person reference where available; otherwise handle linkage in controlled review. Do not promise perfect one-person-one-account enforcement or add a global facial-search database by default. Duplicate responses should offer recovery without revealing which account already exists.

### Privacy and operational requirements for Vietnam

Law 91/2025/QH15 and Decree 356/2025/NĐ-CP took effect on 1 January 2026. Government guidance includes identity-card images and biometric data in the sensitive-data list. Treat the full verification workflow as sensitive, including passport capture. [Law record](https://vanban.chinhphu.vn/?classid=1&docid=214590&pageid=27160&typegroupid=3), [Decree record](https://vanban.chinhphu.vn/?classid=1&docid=216387&pageid=27160&typegroupid=4), [government explanation of sensitive data](https://www2.en.baochinhphu.vn/thu-thap-du-lieu-lam-lo-thong-tin-nhay-cam-co-the-bi-phat-den-60-trieu-dong-102260923101031855.htm).

Before collecting real documents, obtain a deployment-specific privacy/legal review covering necessity and lawful processing, valid consent where applicable, controller/processor responsibilities, vendor agreements, impact-assessment duties, international transfers, children/guardians, user rights and breach response. A cloud region or checkbox alone does not settle these obligations. Exact filing duties and retention periods remain a Phase 0 decision, not a conclusion of this technical plan.

Recommended engineering defaults are no raw document/selfie copies in the application, encryption in transit and at rest, restricted identity roles, audited staff access, and no identity payloads in URLs, analytics, logs, crash reports or session replay. If temporary evidence storage is necessary, use a separate private encrypted store, short-lived access and a policy-driven deletion worker. Specify the vendor's deletion schedule and verify it; deleting the application's copy is insufficient. Preserve legally necessary financial records separately from identity evidence.

## 3. Target production architecture

The logical paths are:

```text
Public browsing -> CDN/WAF -> cached Next.js pages and public assets
Registration -> rate-limited identity API -> contracted eKYC capture/result service
Verified buyer -> waiting room -> account/event admission lease -> booking API
Booking API -> PostgreSQL transactions -> seat, quota, order and payment state
Payment/eKYC provider -> protected webhook ingress -> durable inbox and domain update
Committed outbox -> SQS -> ticket/document, notification and reconciliation workers
Buyer account -> authenticated API -> protected order/ticket/document access
Venue staff -> authenticated scanner API -> atomic ticket redemption
```

Serve customer API routes through a common origin where practical. Route them directly to their owning application pool rather than adding an unnecessary Next.js proxy hop to every seat request. If a Next.js BFF is used for session adaptation, the core must still validate trusted identity and authorization independently.

Use managed edge admission and bot controls; AWS ECS/Fargate is the reference runtime, PostgreSQL with zone failover the authoritative store, Redis a cache, SQS the durable work queue, and private object storage for protected documents. The cloud region and identity-data placement remain subject to latency, contract and privacy review.

API, callback and worker processes can share a repository and domain modules. Separate runtime pools let them have different resource budgets and releases. Bound their database connection pools and provider concurrency as well; separate processes do not remove contention on a shared database.

Key correctness rules:

- Use one authoritative writer for each event's inventory. Read replicas and Redis snapshots never decide who owns a seat.
- Lock the verified identity/event quota and requested seat rows in a consistent order; grant the complete requested group or none. Record expiry using server time and a hold version. Keep transactions short. [PostgreSQL row locks](https://www.postgresql.org/docs/current/explicit-locking.html).
- Scope idempotency keys to actor, sale and operation, and reject a changed request body with a reused key. Calculate prices and fees on the server.
- Commit payment attempts before external requests. A timeout means uncertain status; reconcile using the same merchant reference rather than creating another charge.
- Confirm a purchase only after a validated provider result. Atomically record eligible seat sales, order/payment transitions, stable ticket identities and an outbox event. A payment redirect is not confirmation.
- Persist hold expiry and late-payment policy. A paid result after release must never reclaim another buyer's seat; route it to a tracked refund/reconciliation outcome.
- Use an outbox for work after commit and idempotent consumers. Do not claim exactly-once delivery. [AWS outbox guidance](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html).
- Validate queue admission, account eligibility and buyer quota on protected mutations. Hide the origin, authenticate trusted ingress, protect every alternate route and bind application admission leases to account/event/expiry. Edge queue cookies alone are not the per-person purchase quota.
- Keep provider callbacks and staff endpoints outside the customer waiting room, with their own authentication, request validation and rate limits.
- Online gate redemption must atomically accept a ticket once. Define the venue connectivity fallback and its duplicate-entry risk before launch.

## 4. Proposed repository and data/API boundaries

The following directories are proposed, not created by this task:

```text
apps/web/                  Next.js customer and account experience
apps/api/                  NestJS customer API and booking modules
apps/webhooks/             Isolated payment and identity callback entry points
apps/workers/              SQS consumers, expiry and reconciliation processes
apps/operations/           Organizer, finance, identity review and scanner UI
packages/domain/           Framework-independent booking and identity rules
packages/contracts/        Versioned API schemas and generated client contracts
packages/database/        SQL migrations, transactions, scoped repositories
packages/providers/       eKYC, payment, OTP, email and e-invoice adapters
packages/ui/              Nhịp design tokens and accessible UI components
infra/                     Environment definitions, roles, queues and monitoring
tests/                     Transaction, provider, E2E, security and load suites
```

In the Next.js backend alternative, customer and callback Route Handlers replace the Nest adapters. Keep callback capacity isolated through deployment routing and keep `apps/workers/` independent. Domain rules do not belong in page components, request handlers or process-local memory.

| Domain | Principal records and API contract scope |
| --- | --- |
| Access | `users`, `auth_sessions`, `otp_challenges`; registration, OTP, sessions, passkeys and recovery. Store challenge hashes and throttle verification; never log OTP values. |
| Identity | `identity_subjects`, `identity_claims`, `verification_attempts`, `consent_records`, `review_cases`; start/status/retry verification, provider results, appeals and restricted review. |
| Catalog | `events`, `sale_rules`, `venues`, `sections`, `seats`, `event_seats`; event pages, immutable geometry, prices and versioned availability. |
| Booking | `buyer_event_quotas`, `holds`, `orders`, `order_items`, `idempotency_records`; admission exchange, atomic seat holds, cancellation and checkout. |
| Money | `payment_attempts`, `provider_inbox`, `refunds`, `settlement_records`; payment initiation, server notifications, queries and settlement. |
| Tickets and documents | `tickets`, `ticket_redemptions`, `document_jobs`, `invoice_requests`; wallet, order detail, ticket/document access, invoice status and scanning. |
| Operations | `outbox_events`, `audit_events`, job delivery state; event controls, replay, reconciliation, review and audit. |

Representative routes are `POST /api/v1/registration`, `POST /api/v1/auth/otp/verify`, `POST /api/v1/identity/sessions`, `GET /api/v1/me/verification`, `POST /api/v1/events/{id}/admissions`, `POST /api/v1/events/{id}/holds`, `POST /api/v1/orders/{id}/payments`, `GET /api/v1/me/tickets`, and `POST /api/v1/tickets/{id}/redeem`. Callback paths are `/callbacks/identity/{provider}` and `/callbacks/payments/{provider}`. Final payloads and status codes are Phase 1 contract deliverables.

An authenticated account endpoint derives the owner from the session. Random IDs are not authorization. Signed document URLs require an ownership check, short expiry and a revocation policy. QR credentials must not encode CCCD/passport data. Separate verified identity fields, mutable contact/profile fields and immutable purchase-time recipient/price snapshots.

## 5. Implementation phases and acceptance gates

The ordering below is dependency-based, not a promised delivery date. Team size, budget and provider onboarding times are unknown. Build the inventory proof alongside vendor onboarding so a delayed contract does not stop independent engineering work.

| Phase | Work and deliverables | Exit condition |
| --- | --- | --- |
| 0. Decisions and providers | Confirm queue fairness, identity requirement, document countries, age/guardian and attendee/transfer rules, quota, hold/payment deadlines, refunds and invoicing. Obtain eKYC/OTP/payment sandboxes and contracts, privacy decisions and capacity commitments. Define workload, operating budget, RTO/RPO and review staffing. | Versioned sale policy and architecture decisions; agreed privacy/data-flow plan; named provider owners. Real-ID collection stays disabled until the relevant decisions pass. |
| 1. Foundation and contracts | Create the production monorepo, CI/CD, isolated environments, migrations, secrets, telemetry, auth/session foundation and API contracts. Port the existing colors, layout and components to Next.js. Start private infrastructure and backup setup. | Repeatable deployment and rollback; safe migrations; one authenticated, owner-scoped API path; logs redacted by design. |
| 2A. Inventory correctness proof | Load a 10,000-seat fixture. Implement quota locking, all-or-none holds, expiry/version guards, price snapshots and idempotency. Use a deterministic payment simulator to exercise order confirmation and failure paths early. | Concurrent hold and expiry/payment race tests pass; one active owner per seat; quota cannot be bypassed across sessions. |
| 2B. Registration and eKYC | Implement the registration screens, OTP controls, capture session adapter, server-validated decisions, deduplication, consent records, review/retry/recovery and local eligibility checks. Run vendor-approved test identities and camera/device tests. | Tampered client results cannot verify an account; duplicate and out-of-order results are safe; review and deletion workflows work; new verification outages do not block already verified accounts. |
| 3. Admission and buying | Integrate edge queue and origin restrictions, account/event admission leases, section availability updates, real seat selection and checkout APIs. Use bounded pools and backpressure. | Direct API/alternate-host bypass tests fail; unverified buyers cannot hold seats; conflict and expiry UX works on mobile. |
| 4. Payments and reconciliation | Integrate one payment provider first; implement signed callback validation, durable inbox, pending outcomes, query/retry, settlement and tracked refunds. Separate callback resources and add outbox processing. | Replayed notifications do not duplicate effects; missing callbacks recover through reconciliation; every successful charge maps to a confirmed order or a tracked compensation path. |
| 5. Wallet, documents and operations | Replace local demo storage with owner-scoped orders/tickets. Generate protected Vietnamese PDFs, stable ticket QR credentials, email notifications, invoice requests and authorized e-invoice integration where applicable. Build organizer inventory controls, support/finance views, identity review and online scanners. | Multi-device account history works; one buyer cannot fetch another's documents; ticket scans are atomic; payment acknowledgment and actual issued e-invoice are clearly distinguished. |
| 6. Security, load and recovery | Test the realistic opening spike, hot-seat contention, device/network failures, lost callbacks, queue/worker backlog, Redis loss, DB failover, restoration and provider outages. Run privacy/security review and a sale-day incident rehearsal. | Written results satisfy the agreed workload/SLOs and financial/inventory invariants. Measured capacity sets the admission rate and session cap; provider approvals cover the rehearsal. |
| 7. Controlled launch | Run a smaller real event or capped sale, reconcile all money and tickets, inspect support/review demand, then schedule the 10,000-seat sale with pre-scaled capacity and named on-call owners. | No unexplained allocation or settlement discrepancies; tested pause/resume, support, refund and recovery procedures; explicit go/no-go review. |

A deployable feature is complete only when its error states, permissions, metrics, alerts, support procedure and acceptance evidence exist. The first engineering slice should be a real transaction proof, not a rewrite of every polished prototype screen before correctness is established.

## 6. Verification plan and capacity acceptance

### Identity verification checks

Test valid supported documents, mismatched faces, provider fraud/quality outcomes, expired documents, canceled capture, denied camera permission, limited devices, supported foreign passports and assisted review. Test forged client success, cross-account session swaps, callback replay, stale approval after revocation, repeated paid attempts and two simultaneous claims for the same document. Validate access controls, consent evidence, log redaction and deletion propagation with the contracted provider. Use synthetic/vendor-approved identities rather than real customer IDs for automated load tests.

### Booking and payment checks

Race independent sessions for the same seat and for overlapping seat groups. Race hold expiry against payment confirmation and retry at transaction boundaries. Replay payment events with different delivery IDs, delay callbacks beyond hold expiry, crash a process between commit and notification, redeliver jobs and interrupt a refund. Assert inventory, quota, order, ticket and financial invariants after recovery. Expected seat conflicts and admission rejections must be reported separately from unexpected server failures.

### Capacity workload and targets

Define concurrent waiting visitors, arrival burst shape, authenticated/admitted sessions, request rates and completed orders separately. Illustrative arithmetic: one million arrivals over 60 seconds means `1,000,000 / 60 = 16,666.7` new arrivals/second on average. One poll every 15 seconds from one million waiting visitors means `1,000,000 / 15 = 66,666.7` edge requests/second. These are scenarios, not measurements. Waiting visitors must not poll the booking database or live identity provider.

For admitted sessions, approximate origin demand as active sessions multiplied by requests per session per second, then include background/callback traffic. Derive the safe active-session cap and admission rate from measured API latency, hot-seat contention, connection budgets, provider limits and operating margin. Limit section updates to admitted clients and avoid a one-million-client seat broadcast.

Proposed initial targets are hold API p95 at most 500 ms and p99 at most 1.5 seconds, with unexpected server errors below 0.1% in the agreed admitted workload. These are reviewable targets, not established performance. Zero duplicate seat allocation and no silent loss of successful payment results are correctness requirements regardless of latency.

Cloudflare exposes both active-session and admission-rate controls. Obtain the required service plan and capacity agreement; provider settings do not replace backend safety limits. [Waiting Room settings](https://developers.cloudflare.com/waiting-room/reference/configuration-settings/).

Run distributed end-to-end queue tests with distinct sessions and agreed provider permission. Use simulators for bulk OTP/eKYC/payment traffic and smaller authorized real-provider tests to verify contracts and results. Include slow phones, refresh storms, sold-out traffic, callback bursts, component failure and recovery. Record errors, percentile latency, queue time, database behavior, provider quotas and cost.

Registration is its own capacity and cost project. A million attempted verifications can produce far more cost than the eventual 10,000 ticket sales. Preregister users, cap attempts and vendor concurrency, publish deadlines and provide status/review before the sale. Do not give unverified users a hold while they wait for review.

### Launch checklist

- [ ] Sale, age, document, purchaser-limit, attendee and refund policies are published and implemented.
- [ ] Provider document coverage, security, data-processing terms, quotas and escalation contacts are confirmed.
- [ ] Identity approval/revocation, duplicate linkage, account recovery and assisted review are tested.
- [ ] Seat, quota, payment, outbox and ticket-redemption race tests pass against the real database.
- [ ] Origin bypass, object ownership, staff authorization and sensitive-data exposure checks pass.
- [ ] The agreed one-million-visitor scenario passes; safe admission limits are based on evidence.
- [ ] Backup restoration, pending-payment reconciliation, pause/resume and refund operations are rehearsed.
- [ ] Organizer, finance, identity review, customer support and incident roles are staffed.

## 7. Evidence, artifacts and limitations of this task

### Repository and architecture review performed

Read root `AGENTS.md`, report 001, the prototype README/package configuration, representative account-store and booking code, and the earlier architecture/roadmap drafts. They establish that the existing site uses static HTML/CSS/JavaScript, simulated booking and local-storage accounts. The earlier design named NestJS as a reference choice and explicitly allowed the team's strongest supported backend language. No production Next.js or NestJS application, database schema or infrastructure was found in the inspected application files.

### Framework review performed

Checked the official Next.js backend/self-hosting and NestJS module/standalone documentation. The comparison in this report is an architectural recommendation based on those capabilities and this project's requirements. No benchmark comparing the frameworks was run.

### Identity and Vietnam privacy review performed

Checked official FPT/VNPT product documentation and Vietnamese government legal records/guidance. Current provider pricing, complete international-document coverage, contractual SLAs, government database access and the project's exact legal obligations were not established. They remain explicit Phase 0 decisions. No provider account was opened and no sensitive identity information was transmitted.

### Artifacts

- This file: full implementation plan and required task report.
- `../.archify/explainer-production-identity-plan-20261206-193316/candidate.archify.md`: source of the visual decision/plan.
- `../.archify/explainer-production-identity-plan-20261206-193316/production-identity-plan.html`: explainer output, subject to the artifact verification result recorded below.

### Plan/artifact verification

Archify finalization passed draft validation, HTML delivery and artifact checks with no reported diagnostics. Its explainer mode did not run a browser check, and no visual browser inspection is claimed. The first attempt encountered a sandbox file-publication restriction; rerunning the unchanged candidate with the required local permission completed successfully.

Checked the report's two local artifact references; both exist. Recomputed the source and HTML SHA-256 hashes; both match the successful finalization receipt. Confirmed that no unfinished artifact-generation placeholder remains. No application tests were run because this task changes planning documents only. These checks do not demonstrate production behavior or capacity.

### Remaining limitations

The production system and identity flow are not implemented. Team size, schedule, budget, final framework preference, launch geography beyond Vietnam, accepted passport countries, provider contracts and retention policies remain unknown. No load, security penetration, production failover, legal certification or real payment test was performed in this planning task. The existing static website and exported design images are unchanged.
