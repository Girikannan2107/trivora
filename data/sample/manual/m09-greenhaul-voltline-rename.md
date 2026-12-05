# Project Voltline status (SAMPLE DATA)

Date: 2026-03-02. Author: Leela Menon.

Project Voltline is GreenHaul's in-house charging-slot booking tool for the depot.
Problem: Voltline double-booked charging slots when two drivers booked within the same minute.
Fix: we added a database lock on each slot booking, and double bookings stopped.

Update 2026-09-01: Project Voltline is now called Fleet Charging v2.
