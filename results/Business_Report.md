# Palo Alto EV charging analytics — business report

City of Palo Alto, Electric Vehicle Charging Station Usage (July 2011–December 2020), authentic records; PA-04 metric eligibility.
https://data.paloalto.gov/datasets/194693/electric-vehicle-charging-station-usage-july-2011-dec-2020/

## Validated implementation
259,415 raw staging records; 259,411 canonical; 259,106 base eligible; 81 columns. All 12 masks and annual counts matched PA-04; all 81 fields compared against the approved CSV; duplicate COPY rejected.

## Findings
- 2019: 47,731 eligible recorded starts; 437,690.3 kWh reported across 47,731 energy-eligible records.
- October had the highest 2019 monthly recorded starts (4,440). Inspect coverage and operations around that month rather than infer demand growth.
- The busiest recorded start hour in 2019 was 12:00–12:59 Pacific: 4,566 starts (9.6% of eligible 2019 starts). Review staffing/support during that observed window; actual customer arrivals are unknown.
- The leading recorded site was 475 Cambridge Ave, Palo Alto, California, 94306 with 9,411 location-eligible starts (19.7% of eligible location starts). Investigate local service and pricing context; do not infer capacity shortage.
- Mean reported total duration was 134.8 minutes (n=47,731); mean reported active charging duration was 117.0 minutes (n=47,731). Their difference is not confirmed post-completion idle time.

## Recorded fees (2019; no currency conversion)
- USD: 110,392.56 in recorded fees; n=47,731.

## Recorded-gap screen
DESCRIPTIVE_ONLY
- PORT-44003f10a1fb509e: 45 valid / 45 adjacent opportunities; threshold summaries available.
- PORT-a984f972ee361cca: 54 valid / 54 adjacent opportunities; threshold summaries available.
- PORT-28d0f94a5cfdc3aa: 32 valid / 32 adjacent opportunities; threshold summaries available.
PA-03: first key shares scoped EVSE/system serial with its sibling; latter two share scoped EVSE and serial. Their EVSE maps historically to three MACs/six keys. This does not prove equipment replacement, physical identity or capacity. Recorded location/MAC/port grouping is not a physical charger.
Recorded start/end references only; no actual arrivals, availability, waiting, reservation success, abandonment, demand or replay. Shortfall is hypothetical pair-level max(0, threshold-gap), summarized, not cumulative.

## Recommendations
- Review the observed peak hour and peak month against staffing, maintenance and meter logs before changing operations.
- Prioritize recorded high-activity sites for a follow-up asset inventory and service-quality investigation, not charger allocation based solely on counts.
- Report energy and fees with their independent eligibility denominators; compare fees only within the same recorded currency; confirm tariff and revenue accounting externally.
- Collect actual arrival, queue, reservation, unplug and installed operational capacity data before making any waiting-time or availability claim.
- If recorded-gap summaries are released, use them as an exploratory reference for potential buffer design only; validate with live availability and actual behavior before policy deployment.

## Limitations
Recorded starts are not arrivals; recorded end is not verified availability. No capacity, waiting-time, reservation, causal or replay conclusions. Independent eligibility denominators; partial/boundary years; no driver fields, raw records or personal information. Numeric aggregates with n<5 withheld.
