# Noopaa

A local ride-hailing simulator built with Python, SQLite and a browser interface. Explore the same trip as a rider and a driver, from fare comparison to a rated receipt.

## Run locally

With Python 3.9 or later, run these commands from the project folder.

```sh
python3 -m unittest -v
python3 noopaa.py
```

Open **http://127.0.0.1:8765**. Choose two stops and a ride class, request the ride, then select **Driver**. Accept, arrive, start and finish. Rate the completed trip under **History**. Stop the server with Control-C.

## How dispatch works

- The nearest vehicle in the selected class wins, with ties resolved by name. Completed trips relocate the car.
- The server computes prices in cents from grid distance, estimated time and class multiplier. The browser cannot supply the price.
- SQLite serializes writes with BEGIN IMMEDIATE. A partial unique index prevents competing active trips. Each transition checks both trip ID and expected status and appends an event in the same transaction.
- GET /state returns the most recent 50 trips, active timeline and lifetime totals. POST /quote compares classes. POST /rides handles request, advance, cancel and rate actions.

## Model boundaries

This is a single-user educational prototype with fictional drivers, a schematic Boston grid and simulated movement. No real dispatch, GPS, payments, authentication or external APIs. Use on localhost only. Reload to sync a second browser tab. Local history lives in rides.sqlite3 and is excluded from version control.
