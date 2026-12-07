# A protected booking core for Vietnam ticket sales {#architecture-decision}

Use a modular booking core, PostgreSQL transactions, and managed admission at the edge. Scale API replicas and background workers separately from seat ownership.

- One million visitors create an admission problem; only admitted buyers should reach reservation endpoints.
- Assigned seats require one durable owner per event seat, even when requests race or a server fails.
- Orders, seats and ticket identities can commit together; bank payments still need reconciliation and refunds.
- Managed infrastructure keeps the first production system practical to operate without dividing the booking transaction across services.

@answer scope="Proposed design · Vietnam · 10k assigned seats · 1M visitors"
@meta locale=en style=clean
@source cloudflare title="Cloudflare: waiting-room admission settings" url=https://developers.cloudflare.com/waiting-room/reference/configuration-settings/
@source cloudflare-faq title="Cloudflare: temporary admission overshoot" url=https://developers.cloudflare.com/waiting-room/troubleshooting/
@source postgres title="PostgreSQL: row locking and transaction conflicts" url=https://www.postgresql.org/docs/current/explicit-locking.html
@source rds title="AWS: RDS Multi-AZ instance deployments" url=https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZSingleStandby.html
@source ecs title="AWS: ECS service scaling behavior" url=https://docs.aws.amazon.com/AmazonECS/latest/developerguide/service-auto-scaling.html
@source sqs title="AWS: SQS standard delivery semantics" url=https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/standard-queues.html
@source outbox title="AWS: transactional outbox pattern" url=https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html
@source vnpay title="VNPAY: payment and IPN integration" url=https://sandbox.vnpayment.vn/apis/docs/thanh-toan-pay/pay.html
@source momo title="MoMo: payment notification validation" url=https://developers.momo.vn/v3/docs/payment/api/result-handling/notification/
@source momo-refunds title="MoMo: refunds and refund queries" url=https://developers.momo.vn/v3/docs/payment/api/payment-api/refund/

## How do buyers, booking and payments connect? {#system-overview}

@architecture id=sale-system title="Public traffic, gated booking and durable fulfillment"
| buyers | Buyer browsers | frontend |
| edge | Cloudflare edge | security |
| assets | Static web assets | cloud |
| waiting | Waiting room | cloud | source:cloudflare |
| ingress | Protected ingress | security |
| booking | Booking API replicas | backend |
| database | PostgreSQL primary | database | source:postgres |
| cache | Redis cache | database |
| provider | Payment provider | external | source:vnpay |
| callbacks | Payment IPN service | backend | source:momo |
| relay | Outbox relay | backend | source:outbox |
| jobs | SQS job queues | messagebus | source:sqs |
| workers | Job workers | backend |
| delivery | Email and SMS | external |
| buyers > edge | HTTPS |
| edge > assets | public assets |
| edge > waiting | booking routes |
| waiting > ingress | admitted only | emphasis |
| ingress > booking | authenticated | emphasis |
| booking > database | atomic holds | emphasis |
| booking > cache | cached reads |
| booking > provider | create payment |
| provider > callbacks | signed IPN | security |
| callbacks > database | confirm atomically | emphasis |
| relay > database | read outbox |
| relay > jobs | publish | dashed |
| jobs > workers | retryable work | dashed |
| workers > database | ticket and job state |
| workers > provider | query or refund |
| workers > delivery | notify |

This is a logical component map. The payment callback arrow uses its own protected HTTPS ingress and bypasses the visitor waiting room.

Static web assets include public pages, scripts, images and immutable seat geometry. The booking API serves private orders and authoritative reservation decisions.

The booking API, payment IPN service and workers share core domain modules. They are separate runtime pools so buyer traffic cannot consume all callback capacity.

## Which stack should implement each responsibility? {#stack}

| Responsibility | Proposed choice and reason |
| --- | --- |
| Web experience | Next.js with cached public pages and a browser seat-map client. Public browsing should not invoke one server render per waiting visitor. |
| Admission and bot protection | Cloudflare CDN, WAF, bot controls and Waiting Room. Contract and rehearse the expected peak; choose queue rules before launch. |
| HTTPS ingress | AWS Application Load Balancer with origin restrictions and origin authentication. Route customer, payment and staff traffic to separate application pools. |
| Booking core | NestJS and TypeScript as the reference implementation. Prefer the team's strongest supported backend language if it differs. |
| Application deployment | ECS Fargate services across at least two availability zones. Pre-scale before a scheduled sale; autoscaling handles variation after opening. |
| Authoritative database | RDS PostgreSQL Multi-AZ DB instance deployment, with one writer and a standby in another zone. All allocation decisions use the writer. |
| Connection control | Bounded database pools per application pool, short lock waits and request deadlines. Total connections must stay inside the tested database budget. |
| Cache | Managed Redis for public availability snapshots and soft rate controls. Durable buyer quotas and seat ownership stay in PostgreSQL. |
| Background jobs | SQS Standard queues, separate worker pools, retry limits and dead-letter queues. Fulfillment and notifications may run after checkout returns. |
| Assets and artifacts | S3 origin for versioned public assets and private ticket exports. Serve private files only through authorization or expiring signed access. |
| Payments | One contracted VNPAY or MoMo adapter initially. Verify callback signatures, reference, amount, currency and final status using that provider's rules. |
| Secrets and monitoring | Secrets Manager, scoped service roles, encryption, CloudWatch and OpenTelemetry traces. Alert on payment mismatches and inventory invariant failures. |

The reference deployment uses one AWS region. Select the region after checking Vietnamese user latency, provider connectivity and data-location requirements.

RDS Multi-AZ provides synchronous standby replication and failover. The chosen standby does not serve reads and does not increase write capacity.[](source:rds)

ECS scaling uses metrics and cooldowns. Pre-scaling is a design requirement for the sale opening, rather than assuming new capacity appears immediately.[](source:ecs)

## Why is a modular core the best starting fit? {#tradeoffs}

| Decision | Fit and trade-off |
| --- | --- |
| One transactional booking core | Seat allocation, order confirmation and ticket identity stay inside a local transaction. Modules remain separate in code, while avoiding network failures between those writes. |
| Many API replicas | Each instance handles independent requests, but shares the same database rules. A modular core can run on many machines. |
| One inventory writer per event | Conflicting seat requests meet one authoritative decision point. The trade-off is a tested write-capacity ceiling, controlled through admission. |
| Queue visitors at the edge | The system can welcome demand without exposing the booking database to every refresh. The trade-off is waiting, with a published admission policy. |
| Keep holds synchronous | A buyer gets a definite hold or conflict response. Background queues handle work whose completion can wait. |
| Use managed cloud services | Database replication, queue storage and container scheduling have managed operations. Standing costs and provider dependence remain. |
| Keep the bank outside the transaction | Persist a payment attempt before calling the provider. Reconcile uncertain outcomes and compensate with tracked refunds when needed. |

Separate inventory, orders and payments into microservices only when ownership or scale justifies the added coordination. The initial scope benefits from keeping their consistency rules together.

An active-active inventory writer in several regions would add cross-region coordination for every contested seat. This design favors correctness in one region with zone failover.

There is no universal best architecture. This is the recommended default for one highly contested event, a relational seat model and an unspecified team size.

## How does a successful purchase work? {#purchase-flow}

@sequence id=purchase-success title="Successful payment while the hold is eligible"
| actor buyer | Buyer | frontend |
| actor api | Booking API | backend |
| actor db | PostgreSQL | database |
| actor gateway | Provider | external |
| actor ipn | IPN service | backend |
| buyer | api | Select seats; admission checked |
| api | db | Commit hold, order and quota |
| db | api | Hold ID and expiry | return |
| api | buyer | Reserved until deadline | return |
| buyer | api | Pay with stable request key |
| api | db | Commit payment attempt |
| db | api | Attempt saved | return |
| api | gateway | Create payment with order reference |
| gateway | api | Payment URL | return |
| api | buyer | Open provider checkout | return |
| buyer | gateway | Authorize payment |
| gateway | ipn | Signed success notification |
| ipn | db | Commit confirmation and outbox |
| db | ipn | Durable result | return |
| ipn | gateway | Provider-specific acknowledgment | return |
| buyer | api | Fetch order status |
| api | db | Read authoritative order |
| db | api | Confirmed and ticket IDs | return |
| api | buyer | Confirmed purchase | return |

@steps id=purchase-details
| hold-transaction | PostgreSQL | Lock the buyer quota and requested seat rows in a fixed order. Grant all requested seats or none. Use server expiry and a hold version. | purchase-success | db |
| external-payment | Provider | Call the gateway after committing the attempt. A timeout means unknown status; retry or query using the same provider reference. | purchase-success | gateway |
| payment-confirmation | IPN service | Verify the signature and order data. Deduplicate the result, then lock the order and seats before applying the final status. | purchase-success | ipn |
| final-commit | PostgreSQL | Atomically record payment, sell eligible held seats, confirm the order, create unique ticket identities and append the fulfillment outbox event. | purchase-success | db |

Database locks last only for short transactions. They are released while the buyer interacts with the payment provider.[](source:postgres)

The IPN service acknowledges only after durable handling. If persistence fails, return the provider's retry response and use reconciliation to recover missed outcomes.

Both provider documentation and the payment adapter distinguish a browser redirect from server notification. The application reads the recorded order state before showing confirmation.[](source:vnpay)[](source:momo)

## Which data rules prevent duplicate seat ownership? {#data-rules}

| Record or rule | Enforcement |
| --- | --- |
| Event seat | Primary key on event and seat; store current status, owner, hold version and expiry. This row is the authority for allocation. |
| Buyer quota | Lock a buyer/event quota record when granting or releasing holds. Count active holds and bought tickets according to the sale policy. |
| Hold and order | Link every held seat to its order. Check owner, version and permitted state transition during expiry and confirmation. |
| Payment attempt | Store provider, merchant order reference, expected amount and status before an external call. Enforce unique provider transaction references. |
| Callback inbox | Persist received results and their deduplication identities. Business-state guards prevent duplicate effects even if notification IDs differ. |
| Active ticket | Enforce one valid ticket allocation per event seat. Ticket delivery retries reuse the same ticket identity. |
| Request identity | Uniquely scope retry keys to buyer, sale and operation. Store the input fingerprint and result with the mutation. |
| Outbox | Write a uniquely identified fulfillment event in the same transaction as confirmation. A relay publishes committed events and retries failures. |

The seat lifecycle is `AVAILABLE -> HELD -> SOLD`. Only a guarded expiry or cancellation can return a held seat to `AVAILABLE`.

Avoid an event-wide inventory counter lock on every seat request. Per-seat allocation allows unrelated buyers to reserve different seats concurrently.

Cached seat colors are advisory. A successful database hold is the only reservation guarantee. Bound lock waits so contested seats fail quickly instead of exhausting connections.

Refunding a payment does not automatically release a seat. Release, ticket invalidation and potential resale follow an explicit order policy.

## How do background work and failures behave? {#failure-behavior}

The outbox relay reads committed events and publishes them to SQS. A crash after publishing may cause another publication, so consumers deduplicate and guard state changes.[](source:outbox)

SQS Standard can deliver duplicates and messages out of order. Worker correctness must not depend on receiving each message once or in sequence.[](source:sqs)

| Failure | Result and recovery |
| --- | --- |
| Two buyers request one seat | One transaction wins. Return a normal seat-conflict response to the other buyer; do not queue unlimited lock waiters. |
| Buyer refreshes after a timeout | Look up the stored request identity and return the original hold or order result. |
| Payment succeeds after seat release | Record the money received, preserve the current seat owner and start a tracked refund. A failed refund alerts finance and support. |
| Bank result is still unknown | Show payment pending, query the provider and apply a bounded review policy. Do not issue another payment reference blindly. |
| Callback is duplicated | Record or recognize the receipt, then skip already-applied transitions and ticket creation. |
| Redis fails | Reduce admission and use bounded fallback reads. Continue to enforce durable quotas and seat ownership; never rebuild ownership from cache. |
| Job delivery fails | The order and ticket identity remain durable. Retry jobs, alert on queue age and inspect dead-letter messages. |
| Database writer fails | Pause admission, reconnect after managed failover and retry safely. Never acknowledge a reservation that did not commit. |
| Whole region is unavailable | Keep booking paused. Restore or promote only through the disaster plan; reconcile uncertain inventory and payments before reopening. |
| Two gate scanners see one QR | Use a database transition from valid to used; only the first online scan succeeds. Offline entry needs a separate fallback policy. |

Successful late payments require explicit refund operations and refund-status tracking. A failed callback response does not itself reverse a payment.[](source:momo-refunds)[](source:momo)

## How does admission turn one million visitors into a manageable workload? {#capacity-control}

Waiting-room capacity, arrival rate, active booking sessions, reservation requests and payment throughput are separate measurements.

| Illustrative assumption | Arithmetic and implication |
| --- | --- |
| 1,000,000 visitors poll every 30 seconds | `1,000,000 / 30 = 33,333.3` average polls per second. Absorb them at the edge and spread refresh timing. |
| 5,000 active booking sessions averaging 120 seconds | At steady full occupancy, `5,000 / 120 = 41.7` sessions leave per second. This suggests an average refill rate, not proven capacity. |
| Each active session makes two dynamic requests per second | `5,000 x 2 = 10,000` average API requests per second. Different client behavior changes the workload. |
| 10,000 seats and one ticket per buyer | At most 10,000 buyers can succeed: `10,000 / 1,000,000 = 1%`. Multiple-seat orders lower the number of winners. |

All values in this table are examples. Select the active-session cap and entry rate only after measuring request mix, contention, provider limits and safety headroom.

Cloudflare exposes active-user and entry-rate controls. Its documentation also describes temporary overshoot, so the API needs its own resource budgets.[](source:cloudflare)[](source:cloudflare-faq)

Pre-scale application tasks and verify database and gateway quotas before opening. Reduce admission when hold latency, lock waits, callback errors or connection use rise.

Only admitted buyers receive live section availability. Waiting visitors need queue and sold-out updates, without a global stream of every seat change.

When every remaining seat is held, pause admission and show that inventory is temporarily reserved. Announce final sellout only when seats are sold.

Reopen admission at the tested rate when expired or canceled holds make seats available again.

Keep callback and staff connection budgets reserved. Rehearse login and OTP traffic too; encourage verification before the sale.

## What evidence would justify this design for launch? {#acceptance}

- [ ] Verify the edge provider's contract and measured behavior for one million distinct waiting sessions and the agreed opening burst.
- [ ] Test the admitted workload with realistic seat browsing, retries, bots, group reservations and repeated contention on popular seats.
- [ ] Show one winner for a contested seat and no duplicated valid ticket allocation after failure tests.
- [ ] Race expiry, callbacks and retries; every charged order must become confirmed or enter tracked reconciliation/refund handling.
- [ ] Prove direct-origin and unprotected-route bypasses are blocked. Bind application admission to buyer and sale after edge release.
- [ ] Prove the database connection budget and reserved callback capacity hold while buyer traffic reaches its cap.
- [ ] Drill zone failover, Redis loss, queue duplication, dead-letter recovery and provider downtime.
- [ ] Reconcile gateway payments, orders, valid tickets and refunds after every rehearsal.
- [ ] Agree on latency, error-rate, recovery-time and data-loss targets, then measure them before setting sale limits.
- [ ] Confirm team skills, budget, region choice, payment contracts and venue connectivity before final infrastructure sizing.

No application has been implemented or load-tested in this project. This is an architecture proposal, with explicit rules for proving its fitness.
