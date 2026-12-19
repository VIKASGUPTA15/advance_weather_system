# Weather Pulse — Real-time India Weather Dashboard

A Flask-based real-time weather monitoring dashboard for Indian states, union territories, and major cities. It combines live OpenWeatherMap telemetry, 24-hour & 5-day forecasts, automatic severe weather alerts, persistent history logging (MySQL with automatic local SQLite fallback), CSV export, and JSON REST APIs.

## Features

- **All Indian States & Union Territories**: 33 states/UTs and 170+ cities loaded from `locations.py`.
- **Live Weather Telemetry**: Temperature, feels like, min/max, humidity, wind speed & compass direction, pressure, visibility, cloud cover, sunrise & sunset times.
- **24-Hour & 5-Day Forecast**: Upcoming 3-hour interval cards and 5-day high/low outlook with rain probability.
- **Automated Alert System**:
  - `Extreme Heat` — Temperature > 40°C
  - `Severe Storm` — Wind > 60 km/h, thunderstorm, squall, or tornado
  - `Flood Risk` — Rain, drizzle, or flood conditions
  - `Heat Warning` — Temperature > 35°C
  - `Normal` — Pleasant / safe conditions
- **Alert Popup & Share**: Actionable safety tips with backdrop/Escape dismissal and clipboard/native sharing.
- **Persistent History Dashboard**:
  - DB-wide statistics (total records, states monitored, cities tracked, average temperature, active alerts)
  - Search & filter by keyword, state, and alert level
  - Delete individual rows, clear all records, and export filtered history to CSV
- **Resilient Database Layer**:
  - Uses **MySQL** (`schema.sql`) and auto-creates the database/table if reachable
  - Automatically falls back to local **SQLite** (`weather_system.db`) when MySQL is stopped/unavailable (configurable via `DB_BACKEND`)
- **REST API & Health Check**:
  - `GET /api/states`
  - `GET /api/weather?city=Mumbai&state=Maharashtra&log=1`
  - `GET /api/history?search=&state=&alert=&limit=50`
  - `GET /history/export`
  - `GET /health`

## Setup & Installation

1. **Install dependencies** (using Python 3.10+):
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure environment (optional)**:
   Copy `.env.example` to `.env` and update your OpenWeatherMap API key and MySQL credentials.
   ```bash
   copy .env.example .env
   ```

3. **MySQL setup (optional)**:
   If you want to use MySQL instead of the automatic SQLite fallback, start MySQL and optionally import `schema.sql`:
   ```bash
   mysql -u root -p < schema.sql
   ```
   (The app will also auto-create the database and table on first connection if MySQL is running.)

4. **Run the application**:
   ```bash
   py -3.14 app.py
   ```
   Then open `http://127.0.0.1:5000` in your browser.

## Project Structure

```text
advance_weather_system/
├── app.py              # Flask routes, weather/forecast fetching, alerts, APIs
├── database.py         # MySQL + automatic SQLite fallback data layer
├── locations.py        # Complete Indian states/UTs & cities dictionary
├── setting.py          # Environment-backed configuration (.env loader)
├── schema.sql          # MySQL database schema
├── requirements.txt    # Python dependencies
├── .env.example        # Environment variable template
├── .gitignore
├── static/
│   └── style.css       # Neo-brutalist responsive design system
└── templates/
    ├── index.html      # Main weather & forecast dashboard
    ├── history.html    # Filterable history table, stats & CSV export
    ├── about.html      # Alert guide, API docs, privacy & team info
    └── error.html      # Custom 404 / 500 error page
```

## Team

Made by **Husain Icecreamwala**, **Raj Khade**, and **Vikas Gupta**.

