# GreenHaul engineering memo: telemetry storage (SAMPLE DATA)

Date: 2026-09-15. Author: Arjun Nair, GreenHaul CTO.

## Problem
The single PostgreSQL database slows down every evening: battery telemetry from 40 e-vans arrives every 10 seconds and the route queries time out.

## Decision
Decision: we are switching battery telemetry to a TimescaleDB time-series store. This replaces policy AP-2 for telemetry; route plans stay in PostgreSQL.

## Why
Time-series compression cut the storage in a trial by 70% and evening queries finished in under a second.
