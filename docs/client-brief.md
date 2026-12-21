# Client brief

*A practice scenario. The client is invented.*

**Client:** a service network covering several car brands.
**Sponsor:** head of customer service. **Users:** service agents and their reviewers.

## Problem
Agents search recall notices by hand while the customer waits. Some recalls are missed, and some
customers are told about a recall that belongs to a different car.

## What the first release does
1. Answers a question for one vehicle, with the recall number behind every statement.
2. Says so when nothing matches, and never claims the car is clear.
3. Proposes one next step, which a second person approves.

## Not in this release
Booking systems, VIN lookup, refunds, languages other than English, and public access.

## Accepted when
- Wrong answers stay at or below 5% on questions agreed with the client.
- Every statement cites a recall that supports it.
- No action runs without a reviewer who did not open the case.
- A restart loses no case and repeats no action.

## Questions to settle with the client
- Which is worse for you: a missed recall or a wrong one? This sets the answer threshold.
- Who reviews urgent cases at night?
- How fresh must the recall data be?
- What does an agent's lookup take today, in minutes? Without this there is no way to show value.
