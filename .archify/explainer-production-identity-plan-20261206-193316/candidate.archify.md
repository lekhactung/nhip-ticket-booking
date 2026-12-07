# Next.js can run the backend; isolate the booking work {#production-plan}

Use Next.js for the web experience and a modular NestJS core as the reference design. NestJS is optional. Complete identity verification before sale day, then admit verified buyers at a measured rate.

- Database transactions and admission control protect the 10,000 seats; the framework does not establish capacity.
- Separate web, callback and worker pools protect payment processing from web rendering and background work.
- Store verified eligibility locally so an eKYC outage does not stop already verified buyers.
- Treat one million simultaneous visitors as a tested edge-admission target, not one million database clients.

@answer scope="Proposed production plan · Vietnam · 06 Dec 2026"
@meta locale=en style=clean
@source next title="Next.js backend capabilities and host constraints" url=https://nextjs.org/docs/app/guides/backend-for-frontend
@source nest title="NestJS standalone application contexts" url=https://docs.nestjs.com/standalone-applications
@source fpt title="FPT eKYC capabilities" url=https://docs-vision.fpt.ai/ekyc/i-introduction/gioi-thieu/
@source privacy title="Vietnam Decree 356/2025/ND-CP" url=https://vanban.chinhphu.vn/?classid=1&docid=216387&pageid=27160&typegroupid=4
@source queue title="Cloudflare Waiting Room configuration" url=https://developers.cloudflare.com/waiting-room/reference/configuration-settings/
@source outbox title="AWS transactional outbox" url=https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html

## Why keep NestJS, and when can Next.js replace it? {#framework-choice}

| Decision | Consequence |
| --- | --- |
| Next.js Route Handlers | Can implement booking HTTP endpoints and callbacks. Function timeouts depend on the selected host. Background jobs still need a durable worker runtime. |
| NestJS reference core | Gives identity, inventory, orders and payments a shared module structure. API, callback and standalone worker entry points can reuse those modules. |
| Team strongest in Next.js | Use thin Route Handlers around the same domain package. Preserve isolated callbacks, workers, transactions and admission rules. |
| Either choice | Benchmark the deployment and database. No measured evidence here establishes that either framework is faster. |

The recommendation is an operational choice for this scope. It is not a framework requirement. Next.js documents HTTP backend capabilities; NestJS supports standalone application contexts.[](source:next)[](source:nest)

## Where do web, identity and sale traffic go? {#runtime-design}

@architecture id=production-runtime title="Separate paths for browsing, verification and buying"
| edge | CDN and WAF | security |
| web | Next.js web | frontend |
| identity | Identity API | backend |
| vendor | eKYC provider | external | source:fpt |
| waiting | Waiting room | cloud | source:queue |
| booking | Booking API | backend |
| payment | Payment provider | external |
| callbacks | Callback pool | backend |
| database | PostgreSQL writer | database |
| outbox | Outbox relay | backend | source:outbox |
| jobs | SQS queues | messagebus |
| workers | Job workers | backend |
| edge > web | browsing |
| web > identity | registration |
| identity > vendor | capture session | security |
| identity > database | local eligibility | security |
| edge > waiting | sale traffic |
| waiting > booking | admitted buyers | emphasis |
| booking > database | guarded holds | emphasis |
| booking > payment | payment attempt |
| payment > callbacks | signed result | security |
| vendor > callbacks | verified result | security |
| callbacks > database | durable decision | emphasis |
| outbox > database | committed events |
| outbox > jobs | publish | dashed |
| jobs > workers | retryable work | dashed |

Booking checks account, identity eligibility, event admission and purchaser quota. Callbacks bypass the customer waiting room through protected ingress. Redis is an optional cache outside this simplified map.

The API, identity and callback pools share domain code. Bound database connections separately; separate processes do not remove contention on the shared writer.

## What does verified registration include? {#registration-flow}

@workflow id=registration-verification title="Identity approval is a server-side decision"
| role frontend | User action |
| role backend | Server decision |
| role external | Verification provider |
| role security | Eligibility outcome |
| lane account | Account setup |
| lane checks | Document and person checks |
| lane result | Decision and recovery |
| contact | Verify contact | frontend | account |
| notice | Explain and consent | frontend | account |
| document | Capture document | frontend | checks |
| person | Liveness and face match | external | checks |
| validate | Validate provider result | backend | result |
| approved | Approved? | backend | result |
| verified | Activate buyer eligibility | security | result |
| review | Review or retry | frontend | result |
| contact > notice | |
| notice > document | |
| document > person | |
| person > validate | authenticated result | security |
| validate > approved | |
| approved > verified | yes | emphasis |
| approved > review | no |
| review > document | approved retry |

Accept valid supported CCCD/thẻ căn cước or passports. Confirm issuing-country coverage in the provider contract. Document OCR alone does not prove that the registrant owns the document.

Offer processing, retry, manual review, rejection, camera-denied and recovery screens. Keep duplicate-identity recovery private. An editable profile name must not replace the verified legal identity.

## What identity data should the service retain? {#identity-data}

| Data | Proposed treatment |
| --- | --- |
| Document and selfie images | Prefer vendor capture without application copies. Contract retention, deletion, location and staff access before collecting real documents. |
| Verification decision | Store status, time, provider reference, method and policy version. Check this local record when holding seats. |
| Identity linkage | Use a protected provider/person reference where lawfully available. A keyed document fingerprint can detect the same document, but not every cross-document duplicate. |
| Customer display | Mask identifiers; keep raw evidence out of logs, analytics, URLs, tickets and QR credentials. |
| Exceptions | Provide controlled review and recovery. Do not promise perfect one-person-one-account enforcement. |

Decree 356/2025/ND-CP took effect on 1 January 2026. Complete the deployment-specific privacy and legal review before real capture, including biometric use, children and international transfers.[](source:privacy)

Identity verification is a proposed product rule. This plan does not establish that concert registration has a statutory eKYC requirement.

## What should the team build, and what proves it works? {#delivery-phases}

| Phase | Deliverable and acceptance gate |
| --- | --- |
| 0. Rules and contracts | Agree sale, identity, document-country, age, transfer and refund policies. Obtain provider sandboxes, processing terms and capacity commitments. |
| 1. Foundation | Create production apps, schemas, sessions, CI/CD, secrets and metrics. Deploy and roll back an authenticated owner-scoped API path. |
| 2A. Inventory proof | Prove atomic group holds, quota and expiry/payment races against PostgreSQL using a payment simulator. |
| 2B. Registration | Build the capture/result adapter, consent, duplicate linkage and review. Reject forged client approval and stale provider results. |
| 3. Admission and booking | Connect waiting room, protected origin, account/event admission and seat APIs. Block alternate-route and queue bypass. |
| 4. Payments | Integrate one provider, durable callbacks, pending-state reconciliation, refunds and outbox jobs. Replayed events must not duplicate effects. |
| 5. Buyer and staff tools | Ship server-backed wallet, protected PDFs, invoice requests, organizer controls and atomic online scanning. |
| 6. Rehearsal | Run the agreed peak, hot-seat contention and failure/recovery tests. Set admissions from measured capacity. |
| 7. Pilot and launch | Reconcile a smaller real sale before the full event. Staff support, finance, identity review and incident roles. |

The phases describe dependencies rather than promised dates. Inventory work can proceed while provider onboarding runs. The repository currently contains a browser-only prototype.

## How is the million-visitor target validated? {#capacity-check}

| Scenario | Planning consequence |
| --- | --- |
| One million arrivals in 60 seconds | Illustrative average: `1,000,000 / 60 = 16,666.7` arrivals per second. Agree the burst shape before testing. |
| One poll per visitor every 15 seconds | Illustrative average: `1,000,000 / 15 = 66,666.7` edge requests per second. Waiting users must not poll the booking database. |
| Reservation latency | Proposed target: hold p95 at most 500 ms and p99 at most 1.5 seconds under the agreed admitted workload. Not a measured result. |
| Correctness | No duplicate final seat allocation. Every successful charge needs a confirmed order or a tracked compensation outcome. |
| eKYC demand | Preregister before the sale. Limit paid attempts and provider concurrency; verification costs follow attempts, not ticket count. |

## What must pass before launch? {#launch-gates}

- [ ] Agree the framework choice, sale rules, budget and operating owners.
- [ ] Approve provider document coverage, sensitive-data processing and retention.
- [ ] Pass identity tampering, duplicate, recovery and review tests.
- [ ] Pass seat, quota, expiry, payment and ticket redemption race tests.
- [ ] Prove owner-scoped account and document access with redacted observability.
- [ ] Test the agreed visitor peak and set safe admissions from evidence.
- [ ] Rehearse backup restore, pending-payment recovery, refunds and sale pause/resume.
- [ ] Complete a smaller real sale and reconcile money, orders and tickets.

This page and its companion report are planning artifacts. No production feature or load result is delivered by this task.
