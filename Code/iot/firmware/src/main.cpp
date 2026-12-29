#include <Arduino.h>
#include <WiFi.h>
#include "esp_camera.h"
#include "mqtt_client.h"
#include <ArduinoJson.h>
#include "config.h"

// ── Embedded certs (baked in at build time) ──────────────────────────
extern const uint8_t ca_crt_start[]     asm("_binary_certs_ca_crt_start");
extern const uint8_t ca_crt_end[]       asm("_binary_certs_ca_crt_end");
extern const uint8_t group_crt_start[]  asm("_binary_certs_group_crt_start");
extern const uint8_t group_crt_end[]    asm("_binary_certs_group_crt_end");
extern const uint8_t group_key_start[]  asm("_binary_certs_group_key_start");
extern const uint8_t group_key_end[]    asm("_binary_certs_group_key_end");

// ── AI-Thinker ESP32-CAM pin map ────────────────────────────────────
#define PWDN_GPIO   32
#define RESET_GPIO  -1
#define XCLK_GPIO    0
#define SIOD_GPIO   26
#define SIOC_GPIO   27
#define Y9_GPIO     35
#define Y8_GPIO     34
#define Y7_GPIO     39
#define Y6_GPIO     36
#define Y5_GPIO     21
#define Y4_GPIO     19
#define Y3_GPIO     18
#define Y2_GPIO      5
#define VSYNC_GPIO  25
#define HREF_GPIO   23
#define PCLK_GPIO   22
#define FLASH_GPIO   4

// ── State machine ───────────────────────────────────────────────────
enum State {
    STATE_WIFI,
    STATE_PROVISIONING,
    STATE_RECONNECTING,
    STATE_WAIT_OPERATIONAL,
    STATE_OPERATIONAL
};

const char* stateNames[] = {"WIFI", "PROVISIONING", "RECONNECTING", "WAIT_OPERATIONAL", "OPERATIONAL"};

volatile State state = STATE_WIFI;

void setState(State newState) {
    Serial.printf("[STATE] %s -> %s\n", stateNames[state], stateNames[newState]);
    state = newState;
}

// ── Device identity ─────────────────────────────────────────────────
char device_id[24];
char topic_request[] = "greenhouse/provisioning/request";
char topic_response[64];
char topic_image[64];
char topic_status[64];
int  capture_interval_s = DEFAULT_CAPTURE_INTERVAL_S;

// ── Runtime certs from provisioning (heap-allocated) ────────────────
char* device_cert = nullptr;
char* device_key  = nullptr;

// ── MQTT handles ────────────────────────────────────────────────────
esp_mqtt_client_handle_t mqtt_client = nullptr;
unsigned long last_capture_ms = 0;

// ── Provisioning response buffer (for reassembly) ───────────────────
char* prov_buf = nullptr;
int   prov_buf_len = 0;
int   prov_total_len = 0;

// ── Forward declarations ────────────────────────────────────────────
void initCamera();
void connectWiFi();
void startProvisioningMqtt();
void startOperationalMqtt();
void captureAndPublish();
void buildDeviceId();
void printHeap(const char* label);

// ═══════════════════════════════════════════════════════════════════
// Debug helpers
// ═══════════════════════════════════════════════════════════════════

void printHeap(const char* label) {
    Serial.printf("[HEAP] %s — free: %u bytes, largest block: %u bytes\n",
                  label, ESP.getFreeHeap(), ESP.getMaxAllocHeap());
}

// ═══════════════════════════════════════════════════════════════════
// Camera
// ═══════════════════════════════════════════════════════════════════

void initCamera() {
    Serial.println("[CAM] Initializing...");
    printHeap("before camera init");

    camera_config_t config = {};
    config.ledc_channel = LEDC_CHANNEL_0;
    config.ledc_timer   = LEDC_TIMER_0;
    config.pin_d0       = Y2_GPIO;
    config.pin_d1       = Y3_GPIO;
    config.pin_d2       = Y4_GPIO;
    config.pin_d3       = Y5_GPIO;
    config.pin_d4       = Y6_GPIO;
    config.pin_d5       = Y7_GPIO;
    config.pin_d6       = Y8_GPIO;
    config.pin_d7       = Y9_GPIO;
    config.pin_xclk     = XCLK_GPIO;
    config.pin_pclk     = PCLK_GPIO;
    config.pin_vsync    = VSYNC_GPIO;
    config.pin_href     = HREF_GPIO;
    config.pin_sccb_sda = SIOD_GPIO;
    config.pin_sccb_scl = SIOC_GPIO;
    config.pin_pwdn     = PWDN_GPIO;
    config.pin_reset    = RESET_GPIO;
    config.xclk_freq_hz = 20000000;
    config.pixel_format = PIXFORMAT_JPEG;
    config.frame_size   = FRAME_SIZE;
    config.jpeg_quality = JPEG_QUALITY;
    config.fb_count     = 1;

    esp_err_t err = esp_camera_init(&config);
    if (err != ESP_OK) {
        Serial.printf("[CAM] Init FAILED: 0x%x\n", err);
        Serial.println("[CAM] Check: is this an AI-Thinker board? Are pins correct?");
    } else {
        Serial.println("[CAM] Initialized OK");
        // Test capture
        camera_fb_t* fb = esp_camera_fb_get();
        if (fb) {
            Serial.printf("[CAM] Test capture OK — %u bytes, %dx%d\n", fb->len, fb->width, fb->height);
            esp_camera_fb_return(fb);
        } else {
            Serial.println("[CAM] Test capture FAILED");
        }
    }
    printHeap("after camera init");
}

// ═══════════════════════════════════════════════════════════════════
// WiFi
// ═══════════════════════════════════════════════════════════════════

void connectWiFi() {
    Serial.printf("[WIFI] Connecting to '%s'...\n", WIFI_SSID);
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASS);

    int attempts = 0;
    while (WiFi.status() != WL_CONNECTED && attempts < 40) {
        delay(500);
        Serial.printf(".");
        attempts++;
        if (attempts % 10 == 0) {
            Serial.printf(" (%d/40, status=%d)\n", attempts, WiFi.status());
        }
    }

    if (WiFi.status() == WL_CONNECTED) {
        Serial.printf("\n[WIFI] Connected!\n");
        Serial.printf("[WIFI]   IP:      %s\n", WiFi.localIP().toString().c_str());
        Serial.printf("[WIFI]   Gateway: %s\n", WiFi.gatewayIP().toString().c_str());
        Serial.printf("[WIFI]   RSSI:    %d dBm\n", WiFi.RSSI());
    } else {
        Serial.printf("\n[WIFI] FAILED after %d attempts (status=%d)\n", attempts, WiFi.status());
        Serial.println("[WIFI] Status codes: 1=SSID_NOT_FOUND, 2=AUTH_FAIL, 4=CONNECT_FAIL");
        Serial.println("[WIFI] Restarting in 5s...");
        delay(5000);
        ESP.restart();
    }
    printHeap("after WiFi connect");
}

// ═══════════════════════════════════════════════════════════════════
// Device identity (derived from MAC)
// ═══════════════════════════════════════════════════════════════════

void buildDeviceId() {
    uint8_t mac[6];
    WiFi.macAddress(mac);
    snprintf(device_id, sizeof(device_id), "esp32-%02x%02x%02x%02x%02x%02x",
             mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);

    snprintf(topic_response, sizeof(topic_response),
             "greenhouse/provisioning/response/%s", device_id);
    Serial.printf("[ID] Device: %s\n", device_id);
    Serial.printf("[ID] MAC:    %s\n", WiFi.macAddress().c_str());
    Serial.printf("[ID] Response topic: %s\n", topic_response);
}

// ═══════════════════════════════════════════════════════════════════
// Provisioning MQTT (group cert)
// ═══════════════════════════════════════════════════════════════════

static void prov_event_handler(void* arg, esp_event_base_t base,
                               int32_t event_id, void* event_data) {
    esp_mqtt_event_handle_t event = (esp_mqtt_event_handle_t)event_data;

    switch (event->event_id) {

    case MQTT_EVENT_CONNECTED: {
        Serial.println("[PROV] Connected to broker with group cert");
        int sub_id = esp_mqtt_client_subscribe(mqtt_client, topic_response, 1);
        Serial.printf("[PROV] Subscribed to %s (msg_id=%d)\n", topic_response, sub_id);

        JsonDocument doc;
        doc["device_id"]    = device_id;
        doc["mac_address"]  = WiFi.macAddress();

        char payload[128];
        size_t len = serializeJson(doc, payload);
        Serial.printf("[PROV] Publishing request: %s\n", payload);
        int pub_id = esp_mqtt_client_publish(mqtt_client, topic_request, payload, len, 1, 0);
        Serial.printf("[PROV] Request sent (msg_id=%d)\n", pub_id);
        break;
    }

    case MQTT_EVENT_DATA: {
        Serial.printf("[PROV] DATA event — topic_len=%d, data_len=%d, total=%d, offset=%d\n",
                      event->topic_len, event->data_len, event->total_data_len, event->current_data_offset);

        // Handle potentially fragmented messages
        if (event->total_data_len > 0 && event->data_len < event->total_data_len) {
            if (event->current_data_offset == 0) {
                free(prov_buf);
                prov_total_len = event->total_data_len;
                prov_buf = (char*)malloc(prov_total_len + 1);
                prov_buf_len = 0;
                if (!prov_buf) {
                    Serial.printf("[PROV] FAILED to allocate %d bytes for response\n", prov_total_len);
                    break;
                }
                Serial.printf("[PROV] Allocated %d bytes for fragmented response\n", prov_total_len);
            }
            memcpy(prov_buf + event->current_data_offset, event->data, event->data_len);
            prov_buf_len = event->current_data_offset + event->data_len;
            Serial.printf("[PROV] Fragment: %d/%d bytes received\n", prov_buf_len, prov_total_len);
            if (prov_buf_len < prov_total_len) break;
            prov_buf[prov_total_len] = '\0';
        } else if (event->total_data_len > 0) {
            free(prov_buf);
            prov_buf = (char*)malloc(event->data_len + 1);
            if (!prov_buf) {
                Serial.printf("[PROV] FAILED to allocate %d bytes\n", event->data_len);
                break;
            }
            memcpy(prov_buf, event->data, event->data_len);
            prov_buf[event->data_len] = '\0';
            Serial.printf("[PROV] Complete response: %d bytes\n", event->data_len);
        }

        if (!prov_buf) break;

        Serial.println("[PROV] Parsing JSON response...");
        printHeap("before JSON parse");

        JsonDocument doc;
        DeserializationError err = deserializeJson(doc, prov_buf);
        if (err) {
            Serial.printf("[PROV] JSON parse FAILED: %s\n", err.c_str());
            Serial.printf("[PROV] First 200 chars: %.200s\n", prov_buf);
            free(prov_buf);
            prov_buf = nullptr;
            break;
        }

        const char* cert = doc["cert"];
        const char* key  = doc["key"];
        if (!cert || !key) {
            Serial.println("[PROV] ERROR: Missing cert or key in response");
            free(prov_buf);
            prov_buf = nullptr;
            break;
        }

        free(device_cert);
        free(device_key);
        device_cert = strdup(cert);
        device_key  = strdup(key);

        capture_interval_s = doc["capture_interval_s"] | DEFAULT_CAPTURE_INTERVAL_S;
        strlcpy(topic_image,  doc["mqtt"]["topic_image"]  | "", sizeof(topic_image));
        strlcpy(topic_status, doc["mqtt"]["topic_status"] | "", sizeof(topic_status));

        Serial.printf("[PROV] === Provisioning complete ===\n");
        Serial.printf("[PROV]   Device cert: %d bytes\n", strlen(device_cert));
        Serial.printf("[PROV]   Device key:  %d bytes\n", strlen(device_key));
        Serial.printf("[PROV]   Image topic: %s\n", topic_image);
        Serial.printf("[PROV]   Status topic: %s\n", topic_status);
        Serial.printf("[PROV]   Capture interval: %ds\n", capture_interval_s);

        free(prov_buf);
        prov_buf = nullptr;
        printHeap("after provisioning");

        // Can't stop MQTT client from within its own callback —
        // set flag and handle in loop()
        setState(STATE_RECONNECTING);
        break;
    }

    case MQTT_EVENT_ERROR:
        Serial.println("[PROV] MQTT ERROR event");
        if (event->error_handle) {
            Serial.printf("[PROV]   error_type: %d\n", event->error_handle->error_type);
            if (event->error_handle->error_type == MQTT_ERROR_TYPE_TCP_TRANSPORT) {
                Serial.printf("[PROV]   esp_tls_last_esp_err: 0x%x\n", event->error_handle->esp_tls_last_esp_err);
                Serial.printf("[PROV]   esp_tls_stack_err: 0x%x\n", event->error_handle->esp_tls_stack_err);
                Serial.printf("[PROV]   esp_transport_sock_errno: %d\n", event->error_handle->esp_transport_sock_errno);
            }
        }
        break;

    case MQTT_EVENT_DISCONNECTED:
        Serial.println("[PROV] Disconnected from broker");
        break;

    default:
        Serial.printf("[PROV] Unhandled event: %d\n", event->event_id);
        break;
    }
}

void startProvisioningMqtt() {
    Serial.printf("[PROV] Connecting to mqtts://%s:%d\n", BROKER_HOST, BROKER_PORT);
    Serial.printf("[PROV] CA cert: %d bytes\n", ca_crt_end - ca_crt_start);
    Serial.printf("[PROV] Group cert: %d bytes\n", group_crt_end - group_crt_start);
    Serial.printf("[PROV] Group key: %d bytes\n", group_key_end - group_key_start);
    printHeap("before MQTT init");

    esp_mqtt_client_config_t cfg = {};
    cfg.host            = BROKER_HOST;
    cfg.port            = BROKER_PORT;
    cfg.transport       = MQTT_TRANSPORT_OVER_SSL;
    cfg.cert_pem        = (const char*)ca_crt_start;
    cfg.client_cert_pem = (const char*)group_crt_start;
    cfg.client_key_pem  = (const char*)group_key_start;
    cfg.skip_cert_common_name_check = true;
    cfg.buffer_size     = 8192;
    cfg.out_buffer_size = 2048;

    mqtt_client = esp_mqtt_client_init(&cfg);
    if (!mqtt_client) {
        Serial.println("[PROV] MQTT client init FAILED!");
        return;
    }
    esp_mqtt_client_register_event(mqtt_client, MQTT_EVENT_ANY, prov_event_handler, nullptr);

    esp_err_t err = esp_mqtt_client_start(mqtt_client);
    Serial.printf("[PROV] MQTT start result: %s (0x%x)\n", err == ESP_OK ? "OK" : "FAIL", err);

    setState(STATE_PROVISIONING);
}

// ═══════════════════════════════════════════════════════════════════
// Operational MQTT (device cert)
// ═══════════════════════════════════════════════════════════════════

static void oper_event_handler(void* arg, esp_event_base_t base,
                               int32_t event_id, void* event_data) {
    esp_mqtt_event_handle_t event = (esp_mqtt_event_handle_t)event_data;

    switch (event->event_id) {
    case MQTT_EVENT_CONNECTED:
        Serial.println("[OPER] Connected with device cert — OPERATIONAL");

        {
            JsonDocument doc;
            doc["device_id"] = device_id;
            doc["status"]    = "online";
            doc["ip"]        = WiFi.localIP().toString();
            doc["rssi"]      = WiFi.RSSI();
            doc["free_heap"] = ESP.getFreeHeap();
            char buf[196];
            size_t len = serializeJson(doc, buf);
            int msg_id = esp_mqtt_client_publish(mqtt_client, topic_status, buf, len, 1, 0);
            Serial.printf("[OPER] Status published (msg_id=%d): %s\n", msg_id, buf);
        }

        setState(STATE_OPERATIONAL);
        last_capture_ms = 0;
        break;

    case MQTT_EVENT_DISCONNECTED:
        Serial.println("[OPER] Disconnected, auto-reconnecting...");
        break;

    case MQTT_EVENT_ERROR:
        Serial.println("[OPER] MQTT ERROR event");
        if (event->error_handle) {
            Serial.printf("[OPER]   error_type: %d\n", event->error_handle->error_type);
            if (event->error_handle->error_type == MQTT_ERROR_TYPE_TCP_TRANSPORT) {
                Serial.printf("[OPER]   esp_tls_last_esp_err: 0x%x\n", event->error_handle->esp_tls_last_esp_err);
                Serial.printf("[OPER]   esp_tls_stack_err: 0x%x\n", event->error_handle->esp_tls_stack_err);
            }
        }
        break;

    default:
        break;
    }
}

void startOperationalMqtt() {
    Serial.println("[OPER] Reconnecting with device cert...");
    printHeap("before operational MQTT");

    esp_mqtt_client_config_t cfg = {};
    cfg.host            = BROKER_HOST;
    cfg.port            = BROKER_PORT;
    cfg.transport       = MQTT_TRANSPORT_OVER_SSL;
    cfg.cert_pem        = (const char*)ca_crt_start;
    cfg.client_cert_pem = device_cert;
    cfg.client_key_pem  = device_key;
    cfg.client_id       = device_id;
    cfg.skip_cert_common_name_check = true;
    cfg.buffer_size     = 2048;
    cfg.out_buffer_size = 65536;

    mqtt_client = esp_mqtt_client_init(&cfg);
    if (!mqtt_client) {
        Serial.println("[OPER] MQTT client init FAILED!");
        return;
    }
    esp_mqtt_client_register_event(mqtt_client, MQTT_EVENT_ANY, oper_event_handler, nullptr);

    esp_err_t err = esp_mqtt_client_start(mqtt_client);
    Serial.printf("[OPER] MQTT start result: %s (0x%x)\n", err == ESP_OK ? "OK" : "FAIL", err);
}

// ═══════════════════════════════════════════════════════════════════
// Image capture and publish
// ═══════════════════════════════════════════════════════════════════

void captureAndPublish() {
    printHeap("before capture");

    // Flush stale frame from buffer
    camera_fb_t* stale = esp_camera_fb_get();
    if (stale) esp_camera_fb_return(stale);

    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) {
        Serial.println("[CAM] Capture FAILED — no framebuffer returned");
        return;
    }

    Serial.printf("[CAM] Captured %u bytes (%dx%d), publishing to %s\n",
                  fb->len, fb->width, fb->height, topic_image);

    int msg_id = esp_mqtt_client_publish(
        mqtt_client, topic_image,
        (const char*)fb->buf, fb->len,
        0, 0
    );

    if (msg_id >= 0) {
        Serial.printf("[CAM] Image published OK (msg_id=%d)\n", msg_id);
    } else {
        Serial.printf("[CAM] Image publish FAILED (result=%d)\n", msg_id);
        Serial.println("[CAM] Possible causes: not connected, buffer too small, or network error");
    }

    esp_camera_fb_return(fb);
    printHeap("after capture+publish");
}

// ═══════════════════════════════════════════════════════════════════
// Arduino entry points
// ═══════════════════════════════════════════════════════════════════

void setup() {
    Serial.begin(115200);
    delay(1000);
    Serial.println("\n\n========================================");
    Serial.println("  Smart Greenhouse Camera — Boot");
    Serial.println("========================================");
    Serial.printf("  Firmware compiled: %s %s\n", __DATE__, __TIME__);
    Serial.printf("  ESP32 chip rev:    %d\n", ESP.getChipRevision());
    Serial.printf("  CPU freq:          %d MHz\n", ESP.getCpuFreqMHz());
    Serial.printf("  Flash size:        %u bytes\n", ESP.getFlashChipSize());
    Serial.printf("  PSRAM size:        %u bytes\n", ESP.getPsramSize());
    printHeap("boot");
    Serial.println("========================================\n");

    pinMode(FLASH_GPIO, OUTPUT);
    digitalWrite(FLASH_GPIO, HIGH);
    delay(100);
    digitalWrite(FLASH_GPIO, LOW);

    initCamera();
    connectWiFi();
    buildDeviceId();
    startProvisioningMqtt();
}

unsigned long last_heartbeat_ms = 0;

void loop() {
    // Periodic heartbeat every 10s so we know the loop is alive
    if (millis() - last_heartbeat_ms >= 10000) {
        Serial.printf("[LOOP] state=%s, uptime=%lus, heap=%u\n",
                      stateNames[state], millis() / 1000, ESP.getFreeHeap());
        last_heartbeat_ms = millis();
    }

    switch (state) {
    case STATE_PROVISIONING:
        break;

    case STATE_RECONNECTING:
        Serial.println("[LOOP] Tearing down provisioning MQTT client...");
        esp_mqtt_client_stop(mqtt_client);
        esp_mqtt_client_destroy(mqtt_client);
        mqtt_client = nullptr;
        delay(500);
        startOperationalMqtt();
        setState(STATE_WAIT_OPERATIONAL);
        break;

    case STATE_WAIT_OPERATIONAL:
        // Waiting for oper_event_handler to move us to OPERATIONAL
        break;

    case STATE_OPERATIONAL:
        if (millis() - last_capture_ms >= (unsigned long)capture_interval_s * 1000) {
            captureAndPublish();
            last_capture_ms = millis();
        }
        break;

    default:
        break;
    }

    delay(100);
}
