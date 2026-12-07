# Plan a concert sale for one million visitors {#ticketing-plan}

Support one million visitors at the edge, then admit buyers at a tested rate. Keep seat ownership and order changes in one transactional database.

- The production scope is Vietnam, assigned seats, and about 10,000 tickets for one concert.
- A waiting-room place gives access to booking; it does not reserve a seat or promise a ticket.
- The core correctness rule is one live owner per event seat, even during retries and failures.
- Capacity remains a design target until realistic load tests and provider checks pass.

@answer scope="Vietnam · assigned seats · 10k tickets · proposed design"
@meta locale=en style=clean
@source queue-config title="Cloudflare: waiting-room configuration" url=https://developers.cloudflare.com/waiting-room/reference/configuration-settings/
@source queue-faq title="Cloudflare: limits and temporary overshoot" url=https://developers.cloudflare.com/waiting-room/troubleshooting/
@source postgres-locks title="PostgreSQL: row locks and transactions" url=https://www.postgresql.org/docs/current/explicit-locking.html
@source vnpay title="VNPAY: payment, IPN, query and refund integration" url=https://sandbox.vnpayment.vn/apis/docs/thanh-toan-pay/pay.html
@source momo-ipn title="MoMo: verify server payment notifications" url=https://developers.momo.vn/v3/docs/payment/api/result-handling/notification/
@source momo-codes title="MoMo: pending results and retry handling" url=https://developers.momo.vn/v3/docs/payment/api/result-handling/resultcode/
@source momo-refund title="MoMo: refund and refund-status APIs" url=https://developers.momo.vn/v3/docs/payment/api/payment-api/refund/

## What must the first production release include? {#features}

| Area | Required behavior |
| --- | --- |
| Event discovery | Vietnamese mobile pages; concert time, venue, ticket tiers, fees, sale schedule, accessibility and terms. |
| Accounts | Verify contact details before the sale where possible; secure login, recovery, order history and ownership checks. |
| Fair admission | Pre-sale waiting room; published FIFO or random admission rules; refresh-safe sessions, reconnect behavior and sold-out messages. |
| Seat map | Section and row navigation; zoom, price filters, accessible seats, available/held/sold states and clear conflict feedback. |
| Reservations | Server-owned expiry, countdown, group-seat holds that succeed together, cancellation and safe expiry recovery. |
| Checkout | Final price and fees in VND; seats and prices fixed on the order; purchase limits enforced across holds and completed orders. |
| Payments | Start with one contracted provider; signed IPN handling, pending status, retries, status queries, refunds and reconciliation. |
| Tickets | Issue unique QR credentials after confirmation; ticket wallet, resend and customer support lookup. |
| Venue entry | Staff scanner with atomic first-use acceptance; copied QR codes cannot produce two successful online entries. |
| Organizer tools | Import and validate the seat map, manage prices and blocked seats, schedule/pause sales, review orders and audit changes. |
| Finance and support | Refund workflow, settlement exports, payment/order mismatches, receipts and a support queue for paid-but-unconfirmed cases. |
| Operations and security | Bot controls, rate limits, role permissions, admin MFA, logs, alerts, backups, recovery drills and sale-day staffing. |

Promotions, resale, ticket transfer, dynamic pricing, native apps and multiple payment providers can follow a stable first sale. Offline entry needs a separate duplicate-entry policy.

## How should the system fit together? {#architecture}

@architecture id=purchase-system title="Controlled admission and durable seat ownership"
| visitor | Buyer browser | frontend |
| edge | CDN and WAF | security |
| gate | Waiting room | cloud | source:queue-config |
| api | Booking API | backend |
| database | PostgreSQL | database | source:postgres-locks |
| cache | Redis cache | database |
| provider | Payment provider | external | source:vnpay |
| jobs | Durable job queue | messagebus |
| workers | Background workers | backend |
| delivery | Ticket delivery | external |
| visitor > edge | HTTPS |
| edge > gate | sale routes |
| gate > api | admitted buyers | emphasis |
| api > database | hold and confirm | emphasis |
| api > cache | cached reads | dashed |
| api > provider | payment request |
| provider > api | signed IPN | security |
| database > jobs | outbox relay |
| jobs > workers | retryable jobs |
| workers > delivery | issue and notify |
| workers > provider | query or refund |

@steps id=system-roles
| edge-role | CDN and WAF | Cache public event content and static seat geometry. Keep private orders and live ownership out of shared public caches. | purchase-system | edge |
| gate-role | Waiting room | Keep waiting traffic outside the booking API. Validate admission on every booking route and block direct-origin bypass. | purchase-system | gate |
| api-role | Booking API | Use a modular application with clear account, inventory, order, payment and ticket modules. Scale stateless instances. | purchase-system | api |
| database-role | PostgreSQL | Store authoritative seat state, holds, orders, payments, ticket identities and an outbox in durable transactions. | purchase-system | database |
| workers-role | Background workers | Relay committed outbox events, retry jobs and reconcile payment gaps. Make ticket creation and notifications safe to repeat. | purchase-system | workers |

Keep one authoritative inventory writer per event. Begin with one region and multiple availability zones; define disaster recovery before launch.

Redis accelerates reads and rate controls. Losing Redis must never erase seat ownership or allow a second sale. A cache-only lock is insufficient.

Payment IPN endpoints bypass the visitor queue but require provider authentication. The diagram covers the purchase path; staff tools use separate permissions.

## What prevents overselling and payment mistakes? {#correctness}

| Invariant | Required mechanism |
| --- | --- |
| One seat, one owner | Give every event seat one authoritative row. In a short transaction, check eligibility and update ownership using row locks or conditional writes. Enforce final allocation uniqueness. |
| A group stays together | Lock requested seats in a stable order. Hold every seat or none, with bounded retries for transaction conflicts. |
| A stale screen cannot sell a seat | Treat displayed availability as advisory. Only the database transaction can grant the hold. |
| Refresh cannot create a second order | Scope idempotency keys to buyer and operation; store the request identity and result durably. Reject reuse with changed inputs. |
| One payment cannot issue twice | Verify signature, merchant identity, order, amount and currency. Deduplicate provider transactions and apply guarded order transitions. |
| Expiry cannot reclaim a sold seat | Check hold owner, hold version, current state and server time in the same transaction as expiry or confirmation. |
| A late payment cannot steal a seat | Keep payment state separate from hold state. Reconcile uncertain payments; refund successful late payments when the seat has already been released. |
| A crash cannot lose ticket delivery | Commit order confirmation, seat sale and outbox entry together. Retry fulfillment with one ticket identity per valid seat allocation. |
| One QR cannot admit twice online | Atomically mark a valid ticket used. Concurrent scans return one acceptance and one already-used result. |

PostgreSQL row locks serialize conflicting writes until the transaction ends. Do not hold a database transaction open while the buyer pays.[](source:postgres-locks)

The basic seat lifecycle is `AVAILABLE -> HELD -> SOLD`. A hold may return to `AVAILABLE` through a guarded expiry or cancellation.

An order also needs `PAYMENT_PENDING`, failed/expired outcomes and refund states. A browser countdown alone cannot decide that a bank payment failed.

VNPAY separates the browser return URL from server IPN updates. MoMo requires signature verification and matching order details.[](source:vnpay)[](source:momo-ipn)

Some MoMo results mean processing is still pending. Handle each result for the contracted payment flow; do not treat every nonzero result as final failure.[](source:momo-codes)

Refunds are tracked operations with their own pending and failed outcomes. A rejected notification is not a substitute for a refund request.[](source:momo-refund)[](source:momo-ipn)

## What does one million concurrent users actually mean? {#capacity}

| Workload | Planning implication |
| --- | --- |
| 1,000,000 waiting visitors | Validate waiting-room session capacity, peak arrival handling and bot traffic with the provider. This is not 1,000,000 database connections. |
| 1,000,000 arrivals over 10 seconds | Illustrative average: `1,000,000 / 10 = 100,000` new arrivals per second. Test sharper bursts around the opening time. |
| Each waiting visitor refreshes every 30 seconds | Illustrative average: `1,000,000 / 30 = 33,333.3` refresh requests per second. Handle them at the edge and spread refresh timing. |
| 10,000 sellable seats | At one ticket per buyer, at most 10,000 visitors can win: `10,000 / 1,000,000 = 1%`. Multi-ticket orders reduce the number of winning buyers. |
| Active booking sessions | Derive the admission cap from measured hold latency, lock contention, database connections, API capacity and provider limits. |
| All buyers target one seat | Exactly one hold can win while that seat is available. Return a normal conflict result to other buyers quickly. |

Limit both active sessions and admission rate. Managed waiting-room controls expose these dimensions, but documented limits may temporarily overshoot.[](source:queue-config)[](source:queue-faq)

Keep backend safety limits and reserve capacity even with a managed queue. Public catalog browsing can remain available while booking admissions pause.

Seat-map updates should be scoped to sections and admitted sessions. Avoid sending every seat change to all one million waiting visitors.

@callout level=note title="Targets are not benchmarks"
| No application or load test exists in this empty project yet. None of the figures above establishes delivered capacity. |
| Proposed starting latency targets: hold API p95 at most 500 ms and p99 at most 1.5 seconds for admitted clients. Validate them under an agreed workload. |
| Record arrival rate, waiting visitors, admitted sessions, requests per second and completed payments separately. |

## What should be built first? {#roadmap}

| Stage | Deliverable and exit condition |
| --- | --- |
| 1. Sale rules and provider readiness | Decide queue policy, tickets per verified buyer, hold/payment deadlines, pricing, cancellation and refund rules. Obtain gateway and SMS quotas, capacity commitments and escalation contacts. |
| 2. Inventory and payment proof | Build a small API prototype with the seat/order model, concurrent holds, expiry and a payment simulator. Prove invariants before polishing screens. |
| 3. Complete buyer journey | Build mobile event pages, seating map, reservations, real provider sandbox integration, order wallet and ticket issuance. |
| 4. Staff and finance workflows | Build seat-map import, sale controls, scanning, support lookup, refund tracking, settlement review and audit logs. |
| 5. Load and recovery rehearsal | Integrate admission controls and bot protection. Run the full opening spike, contention, payment delays, worker failures and database failover. |
| 6. Controlled production rollout | Run a smaller real sale, reconcile money and tickets, review results, then raise event traffic limits from evidence. |

Choose the frontend framework and backend language your team can operate. A relational booking core with managed edge, database and queue services is the proposed starting point.

Team size, launch date, infrastructure budget and cloud constraints are still unknown. Estimate cost and schedule after the workload and service commitments are defined.

## What must pass before a large sale? {#launch-checks}

- [ ] Publish queue rules, per-buyer limits, hold duration and behavior when the event sells out.
- [ ] Approve the exact venue map, blocked seats, accessibility labels, price tiers and sellable total.
- [ ] Run many concurrent requests against the same seat; only one hold wins, with no duplicate final allocation.
- [ ] Race expiry against payment confirmation and retries; no sold seat is released and every charged buyer has an order or tracked refund.
- [ ] Replay duplicate and delayed callbacks, provider timeouts and crashes between commits and job delivery; outcomes remain correct.
- [ ] Test the agreed one-million-visitor workload end to end with distinct sessions and distributed load generation; record latency, errors and cost.
- [ ] Verify gateway, OTP and waiting-room limits with providers; use approved payment simulations for bulk load and a smaller real integration rehearsal.
- [ ] Attempt direct API access, queue-token reuse, price tampering and hold hoarding; enforce server-side limits without relying only on shared IP addresses.
- [ ] Fail an API instance, cache, worker and database writer; reduce admissions, recover safely and reconcile before reopening uncertain inventory.
- [ ] Reconcile paid orders, issued tickets, refunds and provider settlement; alert on mismatches and overdue pending payments.
- [ ] Scan one ticket concurrently at two gates; confirm a single online acceptance and document the venue connectivity fallback.
- [ ] Staff sale-day support and incident roles; rehearse pause, recovery and customer communications.
- [ ] Assign owners for privacy, ticket terms, refund policy, receipts and tax setup; settle requirements before launch.
- [ ] Approve recovery-time and recovery-point targets and prove backup restoration without reselling uncertain inventory.
