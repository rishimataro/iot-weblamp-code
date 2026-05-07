from flask import Flask, render_template, jsonify
import RPi.GPIO as GPIO
import threading
import time
import atexit

app = Flask(__name__)

LED1_PIN = 17  # GPIO17, physical pin 11
LED2_PIN = 27  # GPIO27, physical pin 13

GPIO.setmode(GPIO.BCM)
GPIO.setwarnings(False)

GPIO.setup(LED1_PIN, GPIO.OUT)
GPIO.setup(LED2_PIN, GPIO.OUT)

GPIO.output(LED1_PIN, GPIO.LOW)
GPIO.output(LED2_PIN, GPIO.LOW)


state_lock = threading.Lock()

# led_modes:
# - "on": bật LED
# - "off": tắt LED
# - "blink": LED nhấp nháy
led_modes = {
    "led1": "off",
    "led2": "off"
}

blink_running = True
blink_interval = 0.5  # thời gian nhấp nháy, đơn vị giây


def get_led_pin(led_name):
    if led_name == "led1":
        return LED1_PIN
    return LED2_PIN


def set_led(led_name, value):
    """
    Bật/tắt LED theo tên.
    value = True  -> bật
    value = False -> tắt
    """
    pin = get_led_pin(led_name)
    GPIO.output(pin, GPIO.HIGH if value else GPIO.LOW)


def get_gpio_status():
    """
    Lấy trạng thái vật lý hiện tại của LED.
    """
    return {
        "led1": "ON" if GPIO.input(LED1_PIN) == GPIO.HIGH else "OFF",
        "led2": "ON" if GPIO.input(LED2_PIN) == GPIO.HIGH else "OFF"
    }


def get_status_message():
    """
    Trả về trạng thái LED để hiển thị lên web.
    """
    with state_lock:
        current_modes = led_modes.copy()

    return {
        "led_modes": current_modes,
        "gpio_status": get_gpio_status()
    }



def led_worker():
    """
    Luồng chạy nền để xử lý cho từng LED riêng lẻ.
    """
    blink_state = False

    while blink_running:
        with state_lock:
            current_led_modes = led_modes.copy()

        blink_state = not blink_state

        # Xử lý LED 1
        if current_led_modes["led1"] == "on":
            GPIO.output(LED1_PIN, GPIO.HIGH)
        elif current_led_modes["led1"] == "off":
            GPIO.output(LED1_PIN, GPIO.LOW)
        elif current_led_modes["led1"] == "blink":
            GPIO.output(LED1_PIN, GPIO.HIGH if blink_state else GPIO.LOW)

        # Xử lý LED 2
        if current_led_modes["led2"] == "on":
            GPIO.output(LED2_PIN, GPIO.HIGH)
        elif current_led_modes["led2"] == "off":
            GPIO.output(LED2_PIN, GPIO.LOW)
        elif current_led_modes["led2"] == "blink":
            GPIO.output(LED2_PIN, GPIO.HIGH if blink_state else GPIO.LOW)

        time.sleep(blink_interval)


worker_thread = threading.Thread(target=led_worker, daemon=True)
worker_thread.start()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/<led>/<action>", methods=["POST"])
def control_single_led(led, action):

    if led not in ["led1", "led2"]:
        return jsonify({
            "success": False,
            "message": "LED không hợp lệ."
        }), 400

    if action not in ["on", "off", "blink"]:
        return jsonify({
            "success": False,
            "message": "Chế độ không hợp lệ."
        }), 400

    with state_lock:
        led_modes[led] = action

    # Áp dụng ngay khi bật/tắt để giao diện và LED thật phản hồi nhanh hơn
    if action == "on":
        set_led(led, True)
    elif action == "off":
        set_led(led, False)

    led_label = "LED 1" if led == "led1" else "LED 2"

    action_text = {
        "on": "BẬT",
        "off": "TẮT",
        "blink": "NHẤP NHÁY"
    }

    return jsonify({
        "success": True,
        "message": f"{led_label} đã chuyển sang chế độ {action_text[action]}",
        "status": get_status_message()
    })


@app.route("/api/status")
def status():
    return jsonify(get_status_message())


def cleanup():
    global blink_running

    blink_running = False

    try:
        GPIO.output(LED1_PIN, GPIO.LOW)
        GPIO.output(LED2_PIN, GPIO.LOW)
        GPIO.cleanup()
    except Exception:
        pass


atexit.register(cleanup)

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False,
        threaded=True,
        use_reloader=False
    )