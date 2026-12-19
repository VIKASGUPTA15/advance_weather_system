-- Weather Pulse - MySQL Database Schema
-- Import with: mysql -u root -p < schema.sql

CREATE DATABASE IF NOT EXISTS weather_system
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE weather_system;

CREATE TABLE IF NOT EXISTS weather_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    state VARCHAR(100) NOT NULL,
    city VARCHAR(100) NOT NULL,
    temperature FLOAT NOT NULL,
    feels_like FLOAT NULL,
    humidity INT NOT NULL,
    wind_speed FLOAT NOT NULL,
    pressure INT NULL,
    visibility FLOAT NULL,
    weather VARCHAR(150) NOT NULL,
    alert_level VARCHAR(50) NOT NULL,
    recorded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_recorded_at (recorded_at DESC),
    INDEX idx_state_city (state, city),
    INDEX idx_alert_level (alert_level)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

