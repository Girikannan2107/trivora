# Field report: vitals telemetry dropouts at night — root cause and fix

> SAMPLE DATA — fictional.

## Problem
From March 2026, vitals readings from three PHCs went missing for several hours every night. The wearables kept measuring, but the dashboard showed nothing between about 2 am and 6 am, and then a burst of readings arrived after sunrise.

## Root cause
The PHC gateways run on a solar panel and a 12 V battery. Before dawn the battery voltage dipped below 11.6 V and the GSM modem browned out. The gateway lost its uplink, and the modem did not reconnect on its own until the battery recovered in daylight.

## Fix
1. A firmware watchdog that power-cycles the GSM modem when the uplink is lost for more than five minutes.
2. Store-and-forward buffering on the gateway (72 hours of readings), so nothing is lost while offline.
3. Exponential backoff for reconnect retries.
4. A larger battery sized for two days of autonomy, with a low-voltage alarm.

## Outcome
Over six weeks, data completeness rose from 71% to 99.2% across the three PHCs.

## Lesson
Solar-powered gateways need a power budget for the worst night, not the average one, and modems need a watchdog.

## Contact
Vignesh Kumar (VitalLink hardware lead) can share the watchdog firmware and the battery sizing sheet.
