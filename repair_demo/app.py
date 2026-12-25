import os
import sqlite3
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "repair-demo-secret-key-2026")

# ชื่อไฟล์ฐานข้อมูล SQLite (เก็บไว้ในโฟลเดอร์เดียวกับ app.py)
DB_NAME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "repair_system.db")

# ลำดับสถานะงานซ่อมทั้งหมด
STATUSES = [
    "รับเครื่องแล้ว",
    "กำลังตรวจเช็ก",
    "รอการยืนยันราคา",
    "กำลังซ่อม",
    "ซ่อมเสร็จพร้อมรับ",
    "ส่งมอบแล้ว",
    "ไม่สามารถซ่อมได้",
    "ยกเลิกการซ่อม",
]

# การจัดกลุ่มสถานะสำหรับ 3 แท็บ
ACTIVE_STATUSES = ("รับเครื่องแล้ว", "กำลังตรวจเช็ก", "รอการยืนยันราคา", "กำลังซ่อม")
READY_STATUSES = ("ซ่อมเสร็จพร้อมรับ",)
COMPLETED_STATUSES = ("ส่งมอบแล้ว", "ไม่สามารถซ่อมได้", "ยกเลิกการซ่อม")


def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """สร้างตารางฐานข้อมูลและใส่ข้อมูลตัวอย่าง (Seed Data) 7 เคสอัตโนมัติถ้ายังไม่มีข้อมูล"""
    conn = get_db_connection()
    cur = conn.cursor()

    # 1. ตารางใบรับซ่อมหลัก (repairs)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS repairs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tracking_code TEXT UNIQUE NOT NULL,
            customer_name TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            device_type TEXT NOT NULL,
            device_brand_model TEXT NOT NULL,
            serial_number TEXT NOT NULL,
            accessories TEXT,
            problem_description TEXT NOT NULL,
            diagnosis_result TEXT DEFAULT '',
            estimated_price REAL DEFAULT 0,
            final_price REAL DEFAULT 0,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    # 2. ตารางรายการอะไหล่/ค่าแรง (repair_items)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS repair_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repair_id INTEGER NOT NULL,
            item_name TEXT NOT NULL,
            price REAL NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (repair_id) REFERENCES repairs (id) ON DELETE CASCADE
        )
    """)

    # 3. ตารางประวัติการเปลี่ยนสถานะ (status_logs)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS status_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repair_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            note TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (repair_id) REFERENCES repairs (id) ON DELETE CASCADE
        )
    """)

    # ตรวจสอบว่ามีข้อมูลอยู่แล้วหรือไม่ ถ้าไม่มีให้เพิ่ม Seed Data 7 เคส (รหัสตัวเลขล้วน)
    cur.execute("SELECT COUNT(*) FROM repairs")
    if cur.fetchone()[0] == 0:
        now = datetime.now()

        def fmt(dt):
            return dt.strftime("%Y-%m-%d %H:%M:%S")

        seed_jobs = [
            {
                "tracking_code": "001",
                "customer_name": "สมชาย ใจดี",
                "customer_phone": "0812345678",
                "device_type": "Notebook",
                "device_brand_model": "ASUS VivoBook 15",
                "serial_number": "SN-ASUS-9988",
                "accessories": "สายชาร์จแท้, กระเป๋า",
                "problem_description": "เครื่องช้ามาก บูตเข้า Windows นาน",
                "diagnosis_result": "ฮาร์ดดิสก์เดิม (HDD) เริ่มมี Bad Sector แนะนำเปลี่ยนเป็น SSD",
                "estimated_price": 1800,
                "final_price": 1750,
                "status": "ส่งมอบแล้ว",
                "created_at": fmt(now - timedelta(days=30)),
                "updated_at": fmt(now - timedelta(days=27)),
                "items": [
                    ("SSD M.2 NVMe 500GB", 1250, 1),
                    ("ค่าติดตั้งและลง Windows 11", 500, 1),
                ],
                "logs": [
                    ("รับเครื่องแล้ว", "รับเครื่องและตรวจสอบสภาพภายนอกปกติ", now - timedelta(days=30)),
                    ("กำลังตรวจเช็ก", "ช่างเริ่มเช็กสุขภาพ Disk และ RAM", now - timedelta(days=29, hours=20)),
                    ("รอการยืนยันราคา", "แจ้งเปลี่ยน SSD 500GB + ลง Windows ใหม่ ยอด 1,750 บาท", now - timedelta(days=29, hours=18)),
                    ("กำลังซ่อม", "ลูกค้ายืนยันซ่อมผ่านหน้าเว็บ เริ่มเปลี่ยนอะไหล่", now - timedelta(days=29)),
                    ("ซ่อมเสร็จพร้อมรับ", "เทสต์เครื่องเรียบร้อย ทำงานเร็วปกติ", now - timedelta(days=28)),
                    ("ส่งมอบแล้ว", "ลูกค้ารับเครื่องและชำระเงินเรียบร้อย", now - timedelta(days=27)),
                ],
            },
            {
                "tracking_code": "002",
                "customer_name": "สุดา รักเรียน",
                "customer_phone": "0891112222",
                "device_type": "MacBook",
                "device_brand_model": "MacBook Air M1",
                "serial_number": "SN-APPL-4411",
                "accessories": "ไม่มีอุปกรณ์เสริม (ตัวเครื่องอย่างเดียว)",
                "problem_description": "เปิดไม่ติด ชาร์จไฟไม่เข้า",
                "diagnosis_result": "",
                "estimated_price": 0,
                "final_price": 0,
                "status": "รับเครื่องแล้ว",
                "created_at": fmt(now - timedelta(hours=3)),
                "updated_at": fmt(now - timedelta(hours=3)),
                "items": [],
                "logs": [
                    ("รับเครื่องแล้ว", "รับเครื่องไว้รอคิวช่างตรวจเช็กภาคจ่ายไฟ", now - timedelta(hours=3)),
                ],
            },
            {
                "tracking_code": "003",
                "customer_name": "วิชัย เก่งกาจ",
                "customer_phone": "0865554444",
                "device_type": "PC Desktop",
                "device_brand_model": "Custom PC (i5-12400F / RTX 3060)",
                "serial_number": "SN-PC-7788",
                "accessories": "เฉพาะเคส CPU",
                "problem_description": "เล่นเกมแล้วเครื่องดับเอง บ่อยมาก",
                "diagnosis_result": "กำลังเช็กอุณหภูมิ CPU และทดสอบแรงดันไฟ Power Supply",
                "estimated_price": 500,
                "final_price": 0,
                "status": "กำลังตรวจเช็ก",
                "created_at": fmt(now - timedelta(days=1)),
                "updated_at": fmt(now - timedelta(hours=5)),
                "items": [],
                "logs": [
                    ("รับเครื่องแล้ว", "รับเคสคอมพิวเตอร์ไว้ตรวจสอบ", now - timedelta(days=1)),
                    ("กำลังตรวจเช็ก", "ช่างกำลังรัน Stress Test ดูอาการดับ", now - timedelta(hours=5)),
                ],
            },
            {
                "tracking_code": "004",
                "customer_name": "มานี มีสุข",
                "customer_phone": "0823339999",
                "device_type": "Notebook",
                "device_brand_model": "Dell Inspiron 14",
                "serial_number": "SN-DELL-3322",
                "accessories": "สายชาร์จ",
                "problem_description": "หน้าจอแตก เป็นเส้นสีเขียวครึ่งจอ",
                "diagnosis_result": "จอ LED 14 นิ้ว FHD ชำรุด ต้องเปลี่ยนยกพาเนลใหม่ (ประกันอะไหล่ 6 เดือน)",
                "estimated_price": 2800,
                "final_price": 2900,
                "status": "รอการยืนยันราคา",
                "created_at": fmt(now - timedelta(days=2)),
                "updated_at": fmt(now - timedelta(hours=2)),
                "items": [
                    ("จอ LED 14.0 นิ้ว FHD 30-Pin", 2400, 1),
                    ("ค่าบริการเปลี่ยนหน้าจอ", 500, 1),
                ],
                "logs": [
                    ("รับเครื่องแล้ว", "รับเครื่องตรวจสอบรอยแตกที่หน้าจอ", now - timedelta(days=2)),
                    ("กำลังตรวจเช็ก", "เช็กพาร์ทหน้าจอและราคาจากซัพพลายเออร์", now - timedelta(days=1)),
                    ("รอการยืนยันราคา", "เสนอราคาเปลี่ยนจอใหม่รวมค่าแรง 2,900 บาท รอลูกค้ายืนยัน", now - timedelta(hours=2)),
                ],
            },
            {
                "tracking_code": "005",
                "customer_name": "สมชาย ใจดี",
                "customer_phone": "0812345678",
                "device_type": "Notebook",
                "device_brand_model": "ASUS VivoBook 15",
                "serial_number": "SN-ASUS-9988",
                "accessories": "สายชาร์จแท้",
                "problem_description": "คีย์บอร์ดกดไม่ติดบางปุ่ม (ปุ่ม A, S, D)",
                "diagnosis_result": "แผงคีย์บอร์ดเสื่อมสภาพ แนะนำเปลี่ยนคีย์บอร์ดใหม่",
                "estimated_price": 1200,
                "final_price": 1150,
                "status": "รอการยืนยันราคา",
                "created_at": fmt(now - timedelta(days=1, hours=6)),
                "updated_at": fmt(now - timedelta(hours=1)),
                "items": [
                    ("Keyboard ASUS VivoBook 15 (TH/EN)", 750, 1),
                    ("ค่าแรงแกะเปลี่ยนคีย์บอร์ด", 400, 1),
                ],
                "logs": [
                    ("รับเครื่องแล้ว", "รับเครื่องกลับมาตรวจสอบอาการคีย์บอร์ด (เคยซ่อม SSD ไปเมื่อเดือนก่อน)", now - timedelta(days=1, hours=6)),
                    ("กำลังตรวจเช็ก", "ทดสอบสายแพและปุ่มกด พบว่าวงจรคีย์บอร์ดเสีย", now - timedelta(hours=4)),
                    ("รอการยืนยันราคา", "แจ้งราคาเปลี่ยนคีย์บอร์ดใหม่ 1,150 บาท รอลูกค้ายืนยัน", now - timedelta(hours=1)),
                ],
            },
            {
                "tracking_code": "006",
                "customer_name": "นภา สดใส",
                "customer_phone": "0847778888",
                "device_type": "All-in-One",
                "device_brand_model": "HP All-in-One 24",
                "serial_number": "SN-HP-5566",
                "accessories": "Adapter, คีย์บอร์ด, เมาส์",
                "problem_description": "เครื่องร้อนจัด พัดลมเสียงดังมาก",
                "diagnosis_result": "พัดลมระบายความร้อนฝุ่นอุดตันและซิลิโคนแห้ง",
                "estimated_price": 600,
                "final_price": 650,
                "status": "กำลังซ่อม",
                "created_at": fmt(now - timedelta(days=2)),
                "updated_at": fmt(now - timedelta(hours=4)),
                "items": [
                    ("ค่าบริการทำความสะอาด + ทาซิลิโคนใหม่", 650, 1),
                ],
                "logs": [
                    ("รับเครื่องแล้ว", "รับเครื่องไว้ตรวจเช็กระบบระบายความร้อน", now - timedelta(days=2)),
                    ("กำลังตรวจเช็ก", "แกะฝาหลังพบฝุ่นเกาะแน่น", now - timedelta(days=1, hours=10)),
                    ("รอการยืนยันราคา", "แจ้งค่าล้างเครื่องและทาซิลิโคน 650 บาท", now - timedelta(days=1, hours=5)),
                    ("กำลังซ่อม", "ลูกค้ายืนยันซ่อมแล้ว กำลังเป่าฝุ่นและทาซิลิโคนใหม่", now - timedelta(hours=4)),
                ],
            },
            {
                "tracking_code": "007",
                "customer_name": "ธนพล พัฒนา",
                "customer_phone": "0856667777",
                "device_type": "Notebook",
                "device_brand_model": "Lenovo IdeaPad Gaming 3",
                "serial_number": "SN-LEN-1122",
                "accessories": "สายชาร์จ 135W, กระเป๋า",
                "problem_description": "แบตเตอรี่บวม ดันทัชแพดนูนขึ้นมา",
                "diagnosis_result": "แบตเตอรี่เสื่อมสภาพและบวม แนะนำเปลี่ยนด่วนเพื่อความปลอดภัย",
                "estimated_price": 1900,
                "final_price": 1950,
                "status": "ซ่อมเสร็จพร้อมรับ",
                "created_at": fmt(now - timedelta(days=4)),
                "updated_at": fmt(now - timedelta(hours=6)),
                "items": [
                    ("แบตเตอรี่แท้ Lenovo IdeaPad Gaming 3", 1550, 1),
                    ("ค่าแรงเปลี่ยนแบตเตอรี่", 400, 1),
                ],
                "logs": [
                    ("รับเครื่องแล้ว", "รับเครื่องด่วนเนื่องจากแบตบวม", now - timedelta(days=4)),
                    ("กำลังตรวจเช็ก", "ถอดแบตเก่าออกเพื่อความปลอดภัยและเช็กพาร์ท", now - timedelta(days=3)),
                    ("รอการยืนยันราคา", "เสนอราคาเปลี่ยนแบตเตอรี่ใหม่ 1,950 บาท", now - timedelta(days=2, hours=12)),
                    ("กำลังซ่อม", "ลูกค้ายืนยันซ่อม ดำเนินการติดตั้งแบตเตอรี่ใหม่", now - timedelta(days=1)),
                    ("ซ่อมเสร็จพร้อมรับ", "ทดสอบการชาร์จและคายประจุเรียบร้อย รอลูกค้ามารับ", now - timedelta(hours=6)),
                ],
            },
        ]

        for job in seed_jobs:
            cur.execute("""
                INSERT INTO repairs (
                    tracking_code, customer_name, customer_phone, device_type,
                    device_brand_model, serial_number, accessories, problem_description,
                    diagnosis_result, estimated_price, final_price, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                job["tracking_code"], job["customer_name"], job["customer_phone"], job["device_type"],
                job["device_brand_model"], job["serial_number"], job["accessories"], job["problem_description"],
                job["diagnosis_result"], job["estimated_price"], job["final_price"], job["status"],
                job["created_at"], job["updated_at"]
            ))
            repair_id = cur.lastrowid

            for item_name, price, qty in job["items"]:
                cur.execute("""
                    INSERT INTO repair_items (repair_id, item_name, price, quantity)
                    VALUES (?, ?, ?, ?)
                """, (repair_id, item_name, price, qty))

            for log_status, note, log_time in job["logs"]:
                cur.execute("""
                    INSERT INTO status_logs (repair_id, status, note, created_at)
                    VALUES (?, ?, ?, ?)
                """, (repair_id, log_status, note, fmt(log_time)))

    conn.commit()
    conn.close()


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("logged_in"):
            flash("กรุณาเข้าสู่ระบบสำหรับพนักงาน/ช่างซ่อมก่อนใช้งาน", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated_function


def generate_tracking_code(conn):
    """สร้างรหัสติดตามงานเป็นตัวเลขล้วนอัตโนมัติ เช่น 008, 009, 010"""
    cur = conn.execute("SELECT COUNT(*) FROM repairs")
    next_num = cur.fetchone()[0] + 1
    return f"{next_num:03d}"


def recalculate_final_price(conn, repair_id):
    """คำนวณยอดรวมค่าอะไหล่และค่าแรงใหม่อัตโนมัติ"""
    cur = conn.execute(
        "SELECT COALESCE(SUM(price * quantity), 0) AS total FROM repair_items WHERE repair_id = ?",
        (repair_id,),
    )
    total = cur.fetchone()["total"]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "UPDATE repairs SET final_price = ?, updated_at = ? WHERE id = ?",
        (total, now_str, repair_id),
    )
    return total


# ==========================================
# ฝั่งที่ 1: ลูกค้า (ไม่ต้องเข้าสู่ระบบ)
# ==========================================

@app.route("/", methods=["GET", "POST"])
def index():
    repair = None
    items = []
    logs = []
    searched = False

    tracking_input = request.values.get("tracking_code", "").strip()
    last4 = request.values.get("last4", "").strip()

    if tracking_input and last4:
        searched = True
        conn = get_db_connection()

        if tracking_input.isdigit():
            padded_num = tracking_input.zfill(3)
            row = conn.execute(
                "SELECT * FROM repairs WHERE tracking_code = ? OR tracking_code = ? OR UPPER(tracking_code) LIKE ?",
                (tracking_input, padded_num, f"%-{padded_num}"),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM repairs WHERE UPPER(tracking_code) = ?",
                (tracking_input.upper(),),
            ).fetchone()

        if row and row["customer_phone"].endswith(last4) and len(last4) == 4:
            repair = row
            items = conn.execute(
                "SELECT * FROM repair_items WHERE repair_id = ?", (repair["id"],)
            ).fetchall()
            logs = conn.execute(
                "SELECT * FROM status_logs WHERE repair_id = ? ORDER BY created_at DESC, id DESC",
                (repair["id"],),
            ).fetchall()
        else:
            flash("ไม่พบข้อมูล กรุณาตรวจสอบรหัสติดตามงาน (ตัวเลข) และเลขท้ายเบอร์โทร 4 หลักให้ถูกต้อง", "error")
        conn.close()

    return render_template(
        "index.html",
        repair=repair,
        items=items,
        logs=logs,
        searched=searched,
        tracking_code=tracking_input,
        last4=last4,
        statuses=STATUSES,
    )


@app.route("/ticket/image/<tracking_code>")
def ticket_image_download(tracking_code):
    """หน้าสำหรับให้ลูกค้าสแกน QR แล้วดาวน์โหลดภาพใบรับซ่อม (PNG) เก็บไว้"""
    last4 = request.args.get("last4", "").strip()
    conn = get_db_connection()
    repair = conn.execute(
        "SELECT * FROM repairs WHERE UPPER(tracking_code) = ?",
        (tracking_code.upper(),),
    ).fetchone()

    if not repair or (last4 and not repair["customer_phone"].endswith(last4)):
        conn.close()
        return "ไม่พบข้อมูลใบรับซ่อม หรือรหัสยืนยันไม่ถูกต้อง", 404

    items = conn.execute(
        "SELECT * FROM repair_items WHERE repair_id = ?", (repair["id"],)
    ).fetchall()
    logs = conn.execute(
        "SELECT * FROM status_logs WHERE repair_id = ? ORDER BY created_at DESC, id DESC",
        (repair["id"],),
    ).fetchall()
    conn.close()

    return render_template(
        "ticket_download.html",
        repair=repair,
        items=items,
        logs=logs,
    )


@app.route("/customer/respond/<tracking_code>", methods=["POST"])
def customer_respond(tracking_code):
    last4 = request.form.get("last4", "").strip()
    action = request.form.get("action", "")
    customer_note = request.form.get("customer_note", "").strip()

    conn = get_db_connection()
    repair = conn.execute(
        "SELECT * FROM repairs WHERE UPPER(tracking_code) = ?", (tracking_code.upper(),)
    ).fetchone()

    if not repair or not repair["customer_phone"].endswith(last4):
        conn.close()
        flash("ข้อมูลยืนยันตัวตนไม่ถูกต้อง", "error")
        return redirect(url_for("index"))

    if repair["status"] != "รอการยืนยันราคา":
        conn.close()
        flash("ใบงานนี้ไม่ได้อยู่ในสถานะรอการยืนยันราคาแล้ว", "warning")
        return redirect(url_for("index", tracking_code=tracking_code, last4=last4))

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if action == "approve":
        new_status = "กำลังซ่อม"
        note = "ลูกค้ากด 'ยืนยันซ่อม' ผ่านหน้าเว็บไซต์"
    elif action == "cancel":
        new_status = "ยกเลิกการซ่อม"
        note = "ลูกค้ากด 'ไม่ซ่อม / รอติดต่อกลับ' ผ่านหน้าเว็บไซต์"
    else:
        conn.close()
        return redirect(url_for("index", tracking_code=tracking_code, last4=last4))

    if customer_note:
        note += f" (หมายเหตุ: {customer_note})"

    conn.execute(
        "UPDATE repairs SET status = ?, updated_at = ? WHERE id = ?",
        (new_status, now_str, repair["id"]),
    )
    conn.execute(
        "INSERT INTO status_logs (repair_id, status, note, created_at) VALUES (?, ?, ?, ?)",
        (repair["id"], new_status, note, now_str),
    )
    conn.commit()
    conn.close()

    flash(f"บันทึกการตัดสินใจเรียบร้อยแล้ว สถานะปัจจุบัน: {new_status}", "success")
    return redirect(url_for("index", tracking_code=tracking_code, last4=last4))


# ==========================================
# ฝั่งที่ 2: พนักงาน / ช่างซ่อม (ต้อง Login)
# ==========================================

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        if username == "admin" and password == "1234":
            session["logged_in"] = True
            session["username"] = "admin"
            flash("เข้าสู่ระบบสำเร็จ ยินดีต้อนรับช่างซ่อม", "success")
            return redirect(url_for("dashboard"))
        else:
            flash("ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง (ทดลองใช้: admin / 1234)", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("ออกจากระบบเรียบร้อยแล้ว", "success")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    conn = get_db_connection()
    total_jobs = conn.execute("SELECT COUNT(*) FROM repairs").fetchone()[0]
    waiting_confirm = conn.execute(
        "SELECT COUNT(*) FROM repairs WHERE status = 'รอการยืนยันราคา'"
    ).fetchone()[0]
    in_progress = conn.execute(
        "SELECT COUNT(*) FROM repairs WHERE status IN ('รับเครื่องแล้ว', 'กำลังตรวจเช็ก', 'กำลังซ่อม')"
    ).fetchone()[0]
    total_revenue = conn.execute(
        "SELECT COALESCE(SUM(final_price), 0) FROM repairs WHERE status IN ('ซ่อมเสร็จพร้อมรับ', 'ส่งมอบแล้ว')"
    ).fetchone()[0]

    status_counts = {}
    for st in STATUSES:
        cnt = conn.execute("SELECT COUNT(*) FROM repairs WHERE status = ?", (st,)).fetchone()[0]
        status_counts[st] = cnt

    recent_jobs = conn.execute(
        "SELECT * FROM repairs ORDER BY updated_at DESC, id DESC LIMIT 5"
    ).fetchall()
    conn.close()

    return render_template(
        "dashboard.html",
        total_jobs=total_jobs,
        waiting_confirm=waiting_confirm,
        in_progress=in_progress,
        total_revenue=total_revenue,
        status_labels=list(status_counts.keys()),
        status_values=list(status_counts.values()),
        recent_jobs=recent_jobs,
    )


@app.route("/jobs")
@login_required
def jobs():
    q = request.args.get("q", "").strip()
    tab = request.args.get("tab", "active").strip()  # active | ready | completed
    if tab not in ("active", "ready", "completed"):
        tab = "active"

    conn = get_db_connection()

    # นับจำนวนงานในแต่ละแท็บ
    count_active = conn.execute(
        f"SELECT COUNT(*) FROM repairs WHERE status IN ({','.join(['?']*len(ACTIVE_STATUSES))})",
        ACTIVE_STATUSES,
    ).fetchone()[0]
    count_ready = conn.execute(
        f"SELECT COUNT(*) FROM repairs WHERE status IN ({','.join(['?']*len(READY_STATUSES))})",
        READY_STATUSES,
    ).fetchone()[0]
    count_completed = conn.execute(
        f"SELECT COUNT(*) FROM repairs WHERE status IN ({','.join(['?']*len(COMPLETED_STATUSES))})",
        COMPLETED_STATUSES,
    ).fetchone()[0]

    if tab == "active":
        target_statuses = ACTIVE_STATUSES
    elif tab == "ready":
        target_statuses = READY_STATUSES
    else:
        target_statuses = COMPLETED_STATUSES

    placeholders = ",".join(["?"] * len(target_statuses))
    sql = f"SELECT * FROM repairs WHERE status IN ({placeholders})"
    params = list(target_statuses)

    if q:
        sql += " AND (tracking_code LIKE ? OR customer_name LIKE ? OR customer_phone LIKE ? OR serial_number LIKE ? OR device_brand_model LIKE ?)"
        like_q = f"%{q}%"
        params.extend([like_q, like_q, like_q, like_q, like_q])

    sql += " ORDER BY updated_at DESC, id DESC"
    repair_list = conn.execute(sql, params).fetchall()
    conn.close()

    return render_template(
        "jobs.html",
        repairs=repair_list,
        q=q,
        tab=tab,
        count_active=count_active,
        count_ready=count_ready,
        count_completed=count_completed,
    )


@app.route("/jobs/<int:repair_id>/close", methods=["POST"])
@login_required
def close_job(repair_id):
    """ปิดงานซ่อมจากแท็บ/หน้าจัดการ ย้ายไปแท็บ 'เสร็จสิ้น'"""
    close_type = request.form.get("close_type", "done")  # done | unrepairable
    note = request.form.get("note", "").strip()
    next_tab = request.form.get("next_tab", "completed")

    if close_type == "unrepairable":
        new_status = "ไม่สามารถซ่อมได้"
        default_note = "ช่างปิดงานซ่อม: ไม่สามารถซ่อมได้ (ย้ายเข้าประวัติเสร็จสิ้น)"
    else:
        new_status = "ส่งมอบแล้ว"
        default_note = "ช่างปิดงานซ่อม: เสร็จสิ้นและส่งมอบเครื่องคืนลูกค้าเรียบร้อย"

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_note = note if note else default_note

    conn = get_db_connection()
    repair = conn.execute("SELECT * FROM repairs WHERE id = ?", (repair_id,)).fetchone()
    if not repair:
        conn.close()
        flash("ไม่พบใบงานซ่อมนี้", "error")
        return redirect(url_for("jobs"))

    conn.execute(
        "UPDATE repairs SET status = ?, updated_at = ? WHERE id = ?",
        (new_status, now_str, repair_id),
    )
    conn.execute(
        "INSERT INTO status_logs (repair_id, status, note, created_at) VALUES (?, ?, ?, ?)",
        (repair_id, new_status, log_note, now_str),
    )
    conn.commit()
    conn.close()

    flash(f"ปิดงาน {repair['tracking_code']} เรียบร้อย ({new_status})", "success")
    return redirect(url_for("jobs", tab=next_tab))


@app.route("/jobs/new", methods=["GET", "POST"])
@login_required
def create_job():
    if request.method == "POST":
        customer_name = request.form.get("customer_name", "").strip()
        customer_phone = request.form.get("customer_phone", "").strip()
        device_type = request.form.get("device_type", "Notebook").strip()
        device_brand_model = request.form.get("device_brand_model", "").strip()
        serial_number = request.form.get("serial_number", "").strip()
        accessories = request.form.get("accessories", "").strip()
        problem_description = request.form.get("problem_description", "").strip()
        estimated_price = float(request.form.get("estimated_price") or 0)

        conn = get_db_connection()
        tracking_code = generate_tracking_code(conn)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        initial_status = "รับเครื่องแล้ว"

        cur = conn.execute("""
            INSERT INTO repairs (
                tracking_code, customer_name, customer_phone, device_type,
                device_brand_model, serial_number, accessories, problem_description,
                estimated_price, final_price, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            tracking_code, customer_name, customer_phone, device_type,
            device_brand_model, serial_number, accessories, problem_description,
            estimated_price, 0, initial_status, now_str, now_str
        ))
        repair_id = cur.lastrowid

        conn.execute(
            "INSERT INTO status_logs (repair_id, status, note, created_at) VALUES (?, ?, ?, ?)",
            (repair_id, initial_status, "เปิดใบรับซ่อมใหม่เข้าระบบ", now_str),
        )
        conn.commit()
        conn.close()

        flash(f"เปิดใบรับซ่อมสำเร็จ รหัสติดตามงานคือ {tracking_code}", "success")
        return redirect(url_for("job_detail", repair_id=repair_id))

    return render_template("create_job.html")


@app.route("/jobs/<int:repair_id>", methods=["GET", "POST"])
@login_required
def job_detail(repair_id):
    conn = get_db_connection()
    repair = conn.execute("SELECT * FROM repairs WHERE id = ?", (repair_id,)).fetchone()
    if not repair:
        conn.close()
        flash("ไม่พบใบงานซ่อมนี้", "error")
        return redirect(url_for("jobs"))

    if request.method == "POST":
        action = request.form.get("action")
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if action == "update_job":
            diagnosis_result = request.form.get("diagnosis_result", "").strip()
            new_status = request.form.get("status", repair["status"])
            note = request.form.get("note", "").strip()

            conn.execute(
                "UPDATE repairs SET diagnosis_result = ?, status = ?, updated_at = ? WHERE id = ?",
                (diagnosis_result, new_status, now_str, repair_id),
            )
            log_note = note if note else f"ช่างอัปเดตข้อมูลงานซ่อมเป็นสถานะ '{new_status}'"
            conn.execute(
                "INSERT INTO status_logs (repair_id, status, note, created_at) VALUES (?, ?, ?, ?)",
                (repair_id, new_status, log_note, now_str),
            )
            conn.commit()
            flash("บันทึกผลการตรวจเช็กและอัปเดตสถานะเรียบร้อย", "success")

        elif action == "add_item":
            item_name = request.form.get("item_name", "").strip()
            price = float(request.form.get("price") or 0)
            quantity = int(request.form.get("quantity") or 1)
            if item_name and price >= 0 and quantity > 0:
                conn.execute(
                    "INSERT INTO repair_items (repair_id, item_name, price, quantity) VALUES (?, ?, ?, ?)",
                    (repair_id, item_name, price, quantity),
                )
                recalculate_final_price(conn, repair_id)
                conn.commit()
                flash(f"เพิ่มรายการ '{item_name}' เรียบร้อย", "success")

        elif action == "delete_item":
            item_id = request.form.get("item_id")
            conn.execute(
                "DELETE FROM repair_items WHERE id = ? AND repair_id = ?",
                (item_id, repair_id),
            )
            recalculate_final_price(conn, repair_id)
            conn.commit()
            flash("ลบรายการอะไหล่/ค่าแรงเรียบร้อย", "success")

        return redirect(url_for("job_detail", repair_id=repair_id))

    items = conn.execute(
        "SELECT * FROM repair_items WHERE repair_id = ?", (repair_id,)
    ).fetchall()
    logs = conn.execute(
        "SELECT * FROM status_logs WHERE repair_id = ? ORDER BY created_at DESC, id DESC",
        (repair_id,),
    ).fetchall()
    conn.close()

    return render_template(
        "job_detail.html",
        repair=repair,
        items=items,
        logs=logs,
        statuses=STATUSES,
    )


@app.route("/history")
@login_required
def history():
    q = request.args.get("q", "").strip()
    repairs = []
    if q:
        conn = get_db_connection()
        like_q = f"%{q}%"
        repairs = conn.execute("""
            SELECT * FROM repairs
            WHERE serial_number LIKE ? OR customer_phone LIKE ? OR customer_name LIKE ? OR device_brand_model LIKE ?
            ORDER BY created_at DESC
        """, (like_q, like_q, like_q, like_q)).fetchall()
        conn.close()

    return render_template("history.html", repairs=repairs, q=q)


# เริ่มต้นสร้างฐานข้อมูลทันทีที่รันแอป
init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)