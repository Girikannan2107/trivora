# Issue: sensor data gaps every morning

> SAMPLE DATA — fictional. Upload this during the demo.

## What we see
At 12 of our 40 pilot farms the dashboard has gaps between roughly 4 am and 7 am almost every day. The nodes look silent in that window, and then the readings arrive all at once around 8 am. Farmers say the irrigation advice is late on those mornings.

## What we checked
- Node batteries are fine, and the nodes keep logging locally.
- The affected farms are the ones on gateways with the smaller 7 Ah battery.
- We suspected LoRa interference, but the gap pattern does not change with the weather.

## Ask
Has anyone in the hub seen readings disappear at the same time every morning?

Owner: Karthik S (firmware).
