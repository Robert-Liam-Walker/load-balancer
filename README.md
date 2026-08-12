# Application-layer load balancer

An HTTP proxy that spreads client requests across a pool of backend servers, written
for CS 435 (Cloud Networking, Spring 2026), Machine Problem 4: Load Balancing Contest.

Clients send requests to `/proxy/api1` or `/proxy/api2`. The proxy picks a backend,
forwards to `<backend>/api1`, and returns the response. The backends are not uniform
and they do not stay healthy: capacity fluctuates, servers go offline and come back,
some slow down without failing, and a given server may serve only a subset of the
API endpoints. The proxy has to notice all of that from response behavior alone,
because there is no health endpoint and no coordination channel.

`proxy.py` is the deliverable. Everything it needs to decide is inferred from the
requests it has already sent.

## How it balances

**Selection: least outstanding requests.** Each backend carries a live counter,
incremented before dispatch and decremented in a `finally` block so it stays correct
when a request throws. The proxy sends to the eligible server with the fewest requests
in flight, which tracks real capacity better than round robin when servers have
different speeds. Round robin is implemented too and swaps in by switching the
commented lines in `proxy_handler` and in `__main__`.

**Eligibility.** A server is skipped if it is marked offline, marked slow, already
tried for this request, or does not serve the requested API. API support comes from
the capability file. If every server is filtered out, the proxy falls back to the
first one rather than dropping the request.

**Latency backoff.** Each server records its best response time ever seen. The ratio
of best to most recent, raised to `BACKOFF_POWER` (2.0), becomes the probability of
actually using that server: a server responding at its best rate has probability 1, one
responding at half its best speed has probability 0.25. The check is probabilistic
rather than a hard cutoff, so a degraded server keeps receiving a trickle of traffic
and can be observed recovering instead of being starved into permanent exile. On a
skip the proxy re-selects, excluding what it already tried.

**Fail-stop detection.** Three consecutive failures (a non-success status or an
exception) mark a server offline. Any success resets the counter. Offline and slow
flags are cleared on a one-second cycle, so a recovered server is retried promptly
rather than being written off for the rest of the run.

**Fail-slow detection.** A response slower than three times the server's best marks
it slow, which removes it from selection and also excludes that sample from the
running average, so one stall does not poison the baseline the backoff math depends on.

**Adaptive timeouts.** A server with recent failures gets a per-request timeout of
five times its best response time, clamped to between 0.2 and 2.0 seconds. A healthy
server gets the 2.0 second ceiling. Slow backends are abandoned early instead of
occupying a connection while the client waits.

## Layout

```
proxy.py                     the load balancer
proxy_sync.py                earlier synchronous version, kept for comparison
round_robin.py               selection policies, swappable via the imports
round_robin_with_backoff.py    at the top of proxy.py
least_outstanding_requests.py
lor_with_backoffs.py
backup_proxy_handler.py      earlier request-handling path
server.py                    backend simulator          (course-provided, unmodified)
client.py                    load generator             (course-provided, unmodified)
requirements.txt             (course-provided)
capability-files/            backend addresses and the APIs each one serves
test-cases/                  scenario definitions
CS435_MP4_Instructions.pdf   the assignment
```

`server.py`, `client.py`, `requirements.txt`, `test-cases/test_case_0a.txt`,
`test-cases/test_case_0b.txt`, `capability-files/capability_file.txt`, and the
`proxy.py` skeleton came with the course starter code. The body of `proxy.py`, the
selection policies, and the remaining scenarios are the submitted work.

## Running it

```bash
pip install -r requirements.txt
```

`client.py` and `server.py` authenticate requests with a Fernet key that both read
from `./metadata/secret.key`. The key issued for the course is not in this repo.
Generate one before running the harness:

```bash
mkdir -p metadata
python -c "from cryptography.fernet import Fernet; open('metadata/secret.key','wb').write(Fernet.generate_key())"
```

Then start the backends, the proxy, and the load generator in three terminals:

```bash
python server.py --test_case_file ./test-cases/test_case_3.txt
python proxy.py  --capability_file ./capability-files/capability_file.txt --port 8000
python client.py --test_case_file ./test-cases/test_case_3.txt --plot
```

The client reports latency and success rate, and `--plot` draws the run.

## Scenarios

A test case declares the backends and the client workload in one file. Each `Server:`
line sets a delay factor, per-API response time ranges, concurrency limits, which APIs
are active, and optionally an incident: `shutdown` or a slowdown, with a start time and
duration. Each `Client:` line sets requests per second, duration, the api1/api2 ratio,
stickiness, and arrival distribution.

The scenarios cover overload, heterogeneous server capacity, fail-stop, fail-slow, and
mixed conditions. `test_case_3.txt`, for example, runs three servers at 25 rps each and
takes one offline from t=10s to t=22s, so the proxy has to route around it and then
fold it back in.

## Course context

This was a graded assignment, and the contest framing means the scoring favored
throughput and tail latency under the scenarios above. The starter files listed
earlier are the course's, not mine, and the assignment PDF is included because the
proxy's design only makes sense against the constraints it sets.
