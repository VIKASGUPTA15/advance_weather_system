import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import io
from typing import Any

from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
import requests

from database import (
    ALERT_LEVELS,
    clear_weather_history,
    delete_weather_log,
    get_db_status,
    get_history_stats,
    get_logged_states,
    get_weather_history,
    log_weather,
)
from locations import STATE_CITIES
from setting import API_KEY, SECRET_KEY

app = Flask(__name__)
app.secret_key = SECRET_KEY

BASE_URL = "https://api.openweathermap.org/data/2.5/weather"
FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"
REQUEST_TIMEOUT = 10

ALERT_RECOMMENDATIONS = {
    "Extreme Heat": [
        "🧴 Apply sunscreen and wear light-colored clothing",
        "💧 Carry plenty of water to stay hydrated",
        "🕶️ Wear sunglasses and a hat for protection",
        "⏰ Avoid outdoor activities during peak hours (11 AM - 4 PM)",
    ],
    "Severe Storm": [
        "⛈️ Postpone outdoor plans if possible",
        "🏠 Stay indoors and secure loose objects outside",
        "📱 Keep your phone charged for emergencies",
        "🚗 Avoid driving unless absolutely necessary",
    ],
    "Flood Risk": [
        "☔ Carry an umbrella and wear waterproof footwear",
        "🚫 Avoid low-lying areas and flooded roads",
        "🎒 Keep valuables in waterproof bags",
        "📍 Stay updated on weather alerts and traffic conditions",
    ],
    "Heat Warning": [
        "💦 Stay well-hydrated throughout the day",
        "👕 Wear breathable, light-colored clothing",
        "🌳 Seek shade when outdoors",
        "🏃 Limit strenuous outdoor activities",
    ],
    "Normal": [
        "✨ Weather conditions are pleasant today",
        "🚶 Great day for outdoor activities",
        "☀️ Don't forget your sunglasses",
        "🎒 Have a wonderful day!",
    ],
}


def get_alert(temp: float, wind_kmh: float, weather: str) -> str:
    """Classify weather severity into one of the five alert levels."""
    desc = (weather or "").lower()
    if temp > 40:
        return "Extreme Heat"
    if wind_kmh > 60 or "thunderstorm" in desc or "squall" in desc or "tornado" in desc:
        return "Severe Storm"
    if any(term in desc for term in ("rain", "drizzle", "flood")):
        return "Flood Risk"
    if temp > 35:
        return "Heat Warning"
    return "Normal"


def wind_direction(deg: float | int | None) -> str:
    """Convert wind bearing in degrees to a 16-point compass direction."""
    if deg is None:
        return "—"
    directions = [
        "N", "NNE", "NE", "ENE",
        "E", "ESE", "SE", "SSE",
        "S", "SSW", "SW", "WSW",
        "W", "WNW", "NW", "NNW",
    ]
    index = int((float(deg) % 360) / 22.5 + 0.5) % 16
    return directions[index]


def format_local_time(timestamp: int | None, tz_offset_seconds: int = 19800) -> str:
    """Format a UNIX timestamp using the location's UTC offset (defaults to IST)."""
    if not timestamp:
        return "—"
    tz = timezone(timedelta(seconds=tz_offset_seconds))
    return datetime.fromtimestamp(timestamp, tz=tz).strftime("%I:%M %p")


def _request_openweathermap(url: str, city: str, extra_params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Query OpenWeatherMap for an Indian city with safe fallback to city name only."""
    queries = [f"{city},IN", city]
    last_payload: dict[str, Any] = {}

    for query in queries:
        params: dict[str, Any] = {
            "q": query,
            "appid": API_KEY,
            "units": "metric",
        }
        if extra_params:
            params.update(extra_params)

        resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
        try:
            payload = resp.json()
        except ValueError:
            payload = {"cod": str(resp.status_code), "message": "Invalid JSON response from weather service."}

        last_payload = payload
        if str(payload.get("cod")) == "200":
            return payload
        if str(payload.get("cod")) != "404":
            return payload

    return last_payload


def _build_forecast(forecast_payload: dict[str, Any], tz_offset: int) -> dict[str, list[dict[str, Any]]]:
    """Extract upcoming 24-hour slots and 5-day daily summaries from /forecast."""
    items = forecast_payload.get("list") or []
    tz = timezone(timedelta(seconds=tz_offset))

    hourly: list[dict[str, Any]] = []
    for entry in items[:8]:
        dt = datetime.fromtimestamp(entry["dt"], tz=tz)
        hourly.append({
            "time": dt.strftime("%I %p").lstrip("0"),
            "temp": round(entry["main"]["temp"], 1),
            "weather": entry["weather"][0]["description"],
            "humidity": entry["main"]["humidity"],
            "wind": round(entry["wind"]["speed"] * 3.6, 1),
            "pop": round(float(entry.get("pop", 0)) * 100),
        })

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in items:
        dt = datetime.fromtimestamp(entry["dt"], tz=tz)
        grouped[dt.strftime("%Y-%m-%d")].append({
            "dt": dt,
            "temp_min": entry["main"]["temp_min"],
            "temp_max": entry["main"]["temp_max"],
            "humidity": entry["main"]["humidity"],
            "weather": entry["weather"][0]["description"],
            "pop": float(entry.get("pop", 0)) * 100,
        })

    daily: list[dict[str, Any]] = []
    for date_key in sorted(grouped.keys())[:5]:
        bucket = grouped[date_key]
        sample_dt = bucket[0]["dt"]
        common_weather = Counter(b["weather"] for b in bucket).most_common(1)[0][0]
        daily.append({
            "day": sample_dt.strftime("%a"),
            "date": sample_dt.strftime("%d %b"),
            "temp_min": round(min(b["temp_min"] for b in bucket), 1),
            "temp_max": round(max(b["temp_max"] for b in bucket), 1),
            "humidity": round(sum(b["humidity"] for b in bucket) / len(bucket)),
            "weather": common_weather,
            "pop": round(max(b["pop"] for b in bucket)),
        })

    return {"hourly": hourly, "daily": daily}


def fetch_weather_data(city: str, state: str) -> tuple[dict[str, Any] | None, dict[str, list[dict[str, Any]]] | None, str | None]:
    """Fetch live weather and forecast for a city. Returns (data, forecast, error)."""
    if not API_KEY:
        return None, None, "OpenWeatherMap API key is not configured. Set OPENWEATHER_API_KEY in .env."

    try:
        current = _request_openweathermap(BASE_URL, city)
    except requests.Timeout:
        return None, None, "Weather service timed out. Please try again in a moment."
    except requests.RequestException:
        return None, None, "Unable to reach the weather service. Please check your internet connection."

    cod = str(current.get("cod", ""))
    if cod != "200":
        if cod == "401":
            return None, None, "Invalid OpenWeatherMap API key. Please check your .env configuration."
        if cod == "404":
            return None, None, f"Could not find weather data for '{city}, {state}'. Please try another city."
        if cod == "429":
            return None, None, "Weather API rate limit reached. Please wait a moment and try again."
        message = current.get("message", "Unknown error")
        return None, None, f"Weather service error: {message}."

    main = current.get("main", {})
    wind_info = current.get("wind", {})
    sys_info = current.get("sys", {})
    clouds_info = current.get("clouds", {})
    tz_offset = int(current.get("timezone", 19800))

    temp = float(main.get("temp", 0))
    feels_like = round(float(main.get("feels_like", temp)), 1)
    temp_min = round(float(main.get("temp_min", temp)), 1)
    temp_max = round(float(main.get("temp_max", temp)), 1)
    hum = int(main.get("humidity", 0))
    pressure = int(main.get("pressure", 0)) if main.get("pressure") is not None else None
    visibility_m = current.get("visibility")
    visibility_km = round(visibility_m / 1000, 1) if visibility_m is not None else None
    wind_kmh = float(wind_info.get("speed", 0)) * 3.6
    wind_dir = wind_direction(wind_info.get("deg"))
    weather = current.get("weather", [{}])[0].get("description", "unknown")
    alert = get_alert(temp, wind_kmh, weather)

    data = {
        "city": city,
        "resolved_city": current.get("name", city),
        "state": state,
        "temp": round(temp, 1),
        "feels_like": feels_like,
        "temp_min": temp_min,
        "temp_max": temp_max,
        "humidity": hum,
        "wind": round(wind_kmh, 2),
        "wind_dir": wind_dir,
        "pressure": pressure,
        "visibility": visibility_km,
        "clouds": int(clouds_info.get("all", 0)),
        "sunrise": format_local_time(sys_info.get("sunrise"), tz_offset),
        "sunset": format_local_time(sys_info.get("sunset"), tz_offset),
        "weather": weather,
        "alert": alert,
        "recommendations": ALERT_RECOMMENDATIONS.get(alert, ALERT_RECOMMENDATIONS["Normal"]),
        "observed_at": datetime.now().strftime("%d %b %Y, %I:%M %p"),
    }

    forecast = None
    try:
        forecast_payload = _request_openweathermap(FORECAST_URL, city)
        if str(forecast_payload.get("cod")) == "200":
            forecast = _build_forecast(forecast_payload, tz_offset)
    except requests.RequestException:
        forecast = None

    return data, forecast, None


@app.context_processor
def inject_globals() -> dict[str, Any]:
    return {"current_year": datetime.now().year}


@app.route("/", methods=["GET", "POST"])
def index():
    data = None
    forecast = None
    error = None
    selected_state = ""
    selected_city = ""
    db_warning = None

    if request.method == "POST":
        selected_state = request.form.get("state", "").strip()
        selected_city = request.form.get("city", "").strip()

        if not selected_state or not selected_city:
            error = "Please select both a state and a city."
        else:
            data, forecast, error = fetch_weather_data(selected_city, selected_state)
            if data:
                try:
                    log_weather(
                        state=data["state"],
                        city=data["city"],
                        temperature=data["temp"],
                        humidity=data["humidity"],
                        wind_speed=data["wind"],
                        weather=data["weather"],
                        alert_level=data["alert"],
                        feels_like=data["feels_like"],
                        pressure=data["pressure"],
                        visibility=data["visibility"],
                    )
                except Exception as exc:
                    db_warning = f"Weather fetched, but could not save to database: {exc}"

    db_status = get_db_status()
    return render_template(
        "index.html",
        data=data,
        forecast=forecast,
        error=error,
        db_warning=db_warning,
        state_cities=STATE_CITIES,
        selected_state=selected_state,
        selected_city=selected_city,
        db_status=db_status,
    )


@app.route("/history")
def history():
    search = request.args.get("search", "").strip()
    selected_state = request.args.get("state", "").strip()
    selected_alert = request.args.get("alert", "").strip()
    error = None

    try:
        rows = get_weather_history(
            search=search,
            state=selected_state,
            alert=selected_alert,
            limit=100,
        )
        stats = get_history_stats()
        logged_states = get_logged_states()
    except Exception as exc:
        rows = []
        stats = {
            "total_records": 0,
            "states_count": 0,
            "cities_count": 0,
            "avg_temp": None,
            "active_alerts": 0,
        }
        logged_states = []
        error = f"Database error: {exc}"

    db_status = get_db_status()
    return render_template(
        "history.html",
        rows=rows,
        stats=stats,
        logged_states=logged_states,
        alert_levels=ALERT_LEVELS,
        search=search,
        selected_state=selected_state,
        selected_alert=selected_alert,
        error=error,
        db_status=db_status,
    )


@app.route("/history/delete/<int:log_id>", methods=["POST"])
def delete_history_row(log_id: int):
    try:
        deleted = delete_weather_log(log_id)
        if deleted:
            flash("Record deleted successfully.", "success")
        else:
            flash("Record not found.", "error")
    except Exception as exc:
        flash(f"Could not delete record: {exc}", "error")
    return redirect(url_for("history"))


@app.route("/history/clear", methods=["POST"])
def clear_history():
    try:
        count = clear_weather_history()
        flash(f"Cleared {count} record(s) from weather history.", "success")
    except Exception as exc:
        flash(f"Could not clear history: {exc}", "error")
    return redirect(url_for("history"))


@app.route("/history/export")
def export_history():
    search = request.args.get("search", "").strip()
    selected_state = request.args.get("state", "").strip()
    selected_alert = request.args.get("alert", "").strip()

    rows = get_weather_history(
        search=search,
        state=selected_state,
        alert=selected_alert,
        limit=1000,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID",
        "State",
        "City",
        "Temperature (C)",
        "Feels Like (C)",
        "Humidity (%)",
        "Wind Speed (km/h)",
        "Pressure (hPa)",
        "Visibility (km)",
        "Condition",
        "Alert Level",
        "Recorded At",
    ])
    for row in rows:
        writer.writerow([
            row.get("id", ""),
            row.get("state", ""),
            row.get("city", ""),
            round(float(row["temperature"]), 1) if row.get("temperature") is not None else "",
            round(float(row["feels_like"]), 1) if row.get("feels_like") is not None else "",
            row.get("humidity", ""),
            round(float(row["wind_speed"]), 1) if row.get("wind_speed") is not None else "",
            row.get("pressure", "") if row.get("pressure") is not None else "",
            row.get("visibility", "") if row.get("visibility") is not None else "",
            row.get("weather", ""),
            row.get("alert_level", ""),
            row["recorded_at"].strftime("%Y-%m-%d %H:%M:%S") if row.get("recorded_at") else "",
        ])

    filename = f"weather_history_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.route("/about")
def about():
    db_status = get_db_status()
    return render_template("about.html", db_status=db_status)


@app.route("/api/states")
def api_states():
    return jsonify(STATE_CITIES)


@app.route("/api/weather")
def api_weather():
    city = request.args.get("city", "").strip()
    state = request.args.get("state", "").strip()
    should_log = request.args.get("log", "0").strip() in ("1", "true", "yes")

    if not city:
        return jsonify({"error": "Query parameter 'city' is required."}), 400

    data, forecast, error = fetch_weather_data(city, state or "India")
    if error:
        return jsonify({"error": error}), 502

    logged = False
    if should_log and data:
        try:
            log_weather(
                state=data["state"],
                city=data["city"],
                temperature=data["temp"],
                humidity=data["humidity"],
                wind_speed=data["wind"],
                weather=data["weather"],
                alert_level=data["alert"],
                feels_like=data["feels_like"],
                pressure=data["pressure"],
                visibility=data["visibility"],
            )
            logged = True
        except Exception:
            logged = False

    return jsonify({"weather": data, "forecast": forecast, "logged": logged})


@app.route("/api/history")
def api_history():
    search = request.args.get("search", "").strip()
    state = request.args.get("state", "").strip()
    alert = request.args.get("alert", "").strip()
    try:
        limit = int(request.args.get("limit", "50"))
    except ValueError:
        limit = 50

    try:
        rows = get_weather_history(search=search, state=state, alert=alert, limit=limit)
        stats = get_history_stats()
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500

    serialized = []
    for r in rows:
        item = dict(r)
        if item.get("recorded_at"):
            item["recorded_at"] = item["recorded_at"].isoformat()
        serialized.append(item)

    return jsonify({"stats": stats, "count": len(serialized), "records": serialized})


@app.route("/health")
def health():
    db_status = get_db_status()
    return jsonify({
        "status": "ok" if db_status.get("connected") else "degraded",
        "database": db_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


@app.errorhandler(404)
def page_not_found(_err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Endpoint not found."}), 404
    return render_template(
        "error.html",
        code=404,
        title="Page Not Found",
        message="The page you're looking for drifted away with the clouds.",
    ), 404


@app.errorhandler(500)
def internal_server_error(_err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Internal server error."}), 500
    return render_template(
        "error.html",
        code=500,
        title="Unexpected Storm",
        message="Something went wrong on the server. Please try again shortly.",
    ), 500


if __name__ == "__main__":
    app.run(debug=True)
