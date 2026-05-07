from flask import Flask, render_template, jsonify, request
import RPi.GPIO as GPIO
import adafruit_dht
import board
import threading
import time
import atexit

app = Flask(__name__)

# ==================================================
# 1. CẤU HÌNH GPIO SERVO
# ==================================================

SERVO_PIN = 18  # GPIO18, chân vật lý số 12

GPIO.setmode(GPIO.BCM)
GPIO.setwarnings(False)
GPIO.setup(SERVO_PIN, GPIO.OUT)

# Servo SG90 dùng PWM tần số 50Hz
servo_pwm = GPIO.PWM(SERVO_PIN, 50)
servo_pwm.start(0)

# Góc servo mặc định
target_angle = 90

# Nếu True: servo chạy lặp
# Nếu False: servo ngắt
servo_enabled = True

# Biến điều khiển vòng lặp servo
servo_running = True

# Khóa để tránh xung đột khi web cập nhật góc
servo_lock = threading.Lock()


def angle_to_duty(angle):
    """
    Chuyển góc 0-180 thành duty cycle.
    """
    return 2 + (angle / 18)


def move_servo(angle):
    """
    Điều khiển servo quay đến góc chỉ định.
    """
    duty = angle_to_duty(angle)

    servo_pwm.ChangeDutyCycle(duty)
    time.sleep(0.7)

    # Ngắt xung giữ để giảm rè
    servo_pwm.ChangeDutyCycle(0)
    time.sleep(0.25)


def stop_servo():
    """
    Ngắt tín hiệu PWM đến servo.
    """
    servo_pwm.ChangeDutyCycle(0)


def servo_loop():
    """
    Vòng lặp điều khiển servo.

    Nếu servo_enabled = True:
        Servo lặp liên tục: 0° -> target_angle -> 0° -> target_angle...

    Nếu servo_enabled = False:
        Servo ngắt, không chạy.
    """
    global servo_running

    while servo_running:
        with servo_lock:
            enabled = servo_enabled
            angle = target_angle

        if not enabled:
            stop_servo()
            time.sleep(0.3)
            continue

        move_servo(0)
        move_servo(angle)


# Chạy servo ở luồng riêng để không làm treo web server
servo_thread = threading.Thread(target=servo_loop, daemon=True)
servo_thread.start()


# ==================================================
# 2. CẤU HÌNH CẢM BIẾN DHT11/DHT22
# ==================================================

dht_device = adafruit_dht.DHT11(board.D4)

sensor_data = {
    "temperature": None,
    "humidity": None,
    "error": None,
    "updated_at": None
}

sensor_lock = threading.Lock()


def read_sensor_loop():
    """
    Đọc dữ liệu nhiệt độ và độ ẩm từ DHT11/DHT22.
    """
    global sensor_data

    while True:
        try:
            temperature = dht_device.temperature
            humidity = dht_device.humidity

            with sensor_lock:
                sensor_data = {
                    "temperature": round(temperature, 1) if temperature is not None else None,
                    "humidity": round(humidity, 1) if humidity is not None else None,
                    "error": None,
                    "updated_at": time.strftime("%H:%M:%S")
                }

        except RuntimeError as e:
            with sensor_lock:
                sensor_data["error"] = str(e)

        except Exception as e:
            with sensor_lock:
                sensor_data["error"] = "Lỗi nghiêm trọng: " + str(e)

        time.sleep(2.5)


# Chạy cảm biến ở luồng riêng
sensor_thread = threading.Thread(target=read_sensor_loop, daemon=True)
sensor_thread.start()


# ==================================================
# 3. ROUTE TRANG WEB
# ==================================================

@app.route("/")
def index():
    return render_template("index.html")


# ==================================================
# 4. API TRẢ DỮ LIỆU CẢM BIẾN
# ==================================================

@app.route("/api/sensor")
def api_sensor():
    with sensor_lock:
        return jsonify(sensor_data)


# ==================================================
# 5. API ĐIỀU KHIỂN SERVO
# ==================================================

@app.route("/api/servo/angle", methods=["POST"])
def set_servo_angle():
    """
    Nhận góc từ web.

    Nếu angle = 0:
        Ngắt servo.

    Nếu angle từ 1 đến 180:
        Servo chạy lặp liên tục: 0° -> angle -> 0°.
    """
    global target_angle, servo_enabled

    data = request.get_json(silent=True) or {}

    if "angle" not in data:
        return jsonify({
            "success": False,
            "message": "Thiếu tham số angle."
        }), 400

    try:
        angle = int(data["angle"])
    except ValueError:
        return jsonify({
            "success": False,
            "message": "Góc phải là số nguyên."
        }), 400

    if angle < 0 or angle > 180:
        return jsonify({
            "success": False,
            "message": "Góc phải nằm trong khoảng từ 0 đến 180 độ."
        }), 400

    # Trường hợp nhập 0: ngắt servo
    if angle == 0:
        with servo_lock:
            target_angle = 0
            servo_enabled = False

        stop_servo()

        print("[SERVO] Đã ngắt servo", flush=True)

        return jsonify({
            "success": True,
            "message": "Đã ngắt Servo. Nhập góc từ 1 đến 180 để chạy lại.",
            "angle": 0,
            "enabled": False
        })

    # Trường hợp nhập 1-180: servo chạy lặp
    with servo_lock:
        target_angle = angle
        servo_enabled = True

    print(f"[SERVO] Nhận góc mới: {angle}", flush=True)

    return jsonify({
        "success": True,
        "message": f"Đã cập nhật góc {angle}°. Servo đang lặp: 0° → {angle}° → 0°.",
        "angle": angle,
        "enabled": True
    })


@app.route("/api/servo/status")
def servo_status():
    with servo_lock:
        angle = target_angle
        enabled = servo_enabled

    if enabled:
        description = f"Servo đang lặp: 0° → {angle}° → 0°."
    else:
        description = "Servo đang được ngắt."

    return jsonify({
        "enabled": enabled,
        "target_angle": angle,
        "description": description
    })


# ==================================================
# 6. DỌN TÀI NGUYÊN KHI THOÁT
# ==================================================

def cleanup():
    global servo_running

    servo_running = False

    try:
        stop_servo()
        servo_pwm.stop()
    except Exception:
        pass

    try:
        dht_device.exit()
    except Exception:
        pass

    try:
        GPIO.cleanup()
    except Exception:
        pass


atexit.register(cleanup)


# ==================================================
# 7. CHẠY WEB SERVER
# ==================================================

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False,
        use_reloader=False
    )
    