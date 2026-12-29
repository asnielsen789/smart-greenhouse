#pragma once

// WiFi — set these to match your hotspot
#define WIFI_SSID     "your-ssid"
#define WIFI_PASS     "your-password"

// MQTT broker — Windows Mobile Hotspot gateway IP
#define BROKER_HOST   "192.168.137.1"
#define BROKER_PORT   8883

// Camera capture settings
#define DEFAULT_CAPTURE_INTERVAL_S  10
#define JPEG_QUALITY                12   // 0-63, lower = better quality
#define FRAME_SIZE                  FRAMESIZE_VGA  // 640x480
