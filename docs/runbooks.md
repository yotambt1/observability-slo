# Runbooks

## Fast burn
**Page.** The service is burning its error budget at least 14.4× faster than it can afford: at this rate a 30-day budget is gone in about two days. Both the 1-hour and the 5-minute windows are over the threshold, so it's happening now.

1. Open *checkout – SLOs & error budget* in Grafana. Which SLO is it: availability or latency?
2. **Availability:** in Explore → Loki, run `{service_name="checkout"} |= "error"`. Click a line's TraceID to open the failing request in Tempo and see which span failed (here: `charge-card`, the payment provider).
3. **Latency:** in Explore → Tempo, search `{resource.service.name="checkout" && duration > 300ms}` and look for the slowest span.
4. Mitigate first (roll back, fail over, turn off the feature flag), then investigate.
5. Once the 5-minute window recovers, the alert resolves on its own.

## Slow burn
**Ticket.** Budget is burning about 6× too fast over 6 hours: at this rate it's gone in about five days. This isn't an emergency, but it needs an owner this week.

1. Same dashboards, but look at the 6-hour trend: is it a steady degradation (a dependency getting slower, a leak) or many small spikes?
2. Open a ticket with the graph, the SLO and the remaining budget.
