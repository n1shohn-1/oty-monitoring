import asyncio
import json
import random
import asyncpg
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

app = FastAPI()

DATABASE_URL = "postgresql://postgres1:TWgnz5UoW6XQe54w7cRgU6LNepo2eZhs@dpg-dae6iron74is73cjgu3g-a:5432/railway_db_glvt"

db_pool = None

INITIAL_TRAINS = [
    ('AFR-01', 'Afrosiyob Express', 'high_speed', 'Toshkent - Samarqand - Buxoro', 'Yo''lovchi', 41.2995, 69.2401, 210, True, 5, 'Harakatlanmoqda 🟢', 'O. Zokirov', False),
    ('AFR-02', 'Afrosiyob Tezkor', 'high_speed', 'Buxoro - Samarqand - Toshkent', 'Yo''lovchi', 39.7747, 64.4286, 195, True, 8, 'Harakatlanmoqda 🟢', 'A. Karimov', False),
    ('SHQ-101', 'Sharq Poezdi', 'passenger', 'Toshkent - Qarshi', 'Yo''lovchi', 41.2995, 69.2401, 85, True, 12, 'Harakatlanmoqda 🟢', 'M. Rahimov', False),
    ('SHQ-102', 'Sharq Express', 'passenger', 'Qarshi - Toshkent', 'Yo''lovchi', 38.8605, 65.7890, 0, False, 2, 'Bekatda to''xtagan 🟡', 'S. Narzullayev', False),
    ('NFT-909', 'Sanoat Neft Tarkibi', 'freight', 'Buxoro - Farg''ona', 'Neft Mahsulotlari (Xavfli)', 39.7747, 64.4286, 62, True, 45, 'Harakatlanmoqda 🟢', 'E. Axmedov', False),
    ('YUK-301', 'O''zbekiston Kon-Metall', 'freight', 'Olmaliq - Navoiy', 'Ruda va Metall', 40.8546, 69.6053, 55, True, 15, 'Harakatlanmoqda 🟢', 'B. Qodirov', False),
    ('YUK-302', 'Qishloq Xo''jaligi Yuk', 'freight', 'Andijon - Toshkent', 'Bug''doy va Paxta', 40.7821, 72.3442, 48, True, 10, 'Harakatlanmoqda 🟢', 'D. Umarov', False),
    ('PAS-501', 'Toshkent - Marg''ilon', 'passenger', 'Toshkent - Farg''ona', 'Yo''lovchi', 41.2995, 69.2401, 72, True, 18, 'Harakatlanmoqda 🟢', 'X. G''ofurov', False),
    ('PAS-502', 'Termiz Yo''lovchi', 'passenger', 'Toshkent - Termiz', 'Yo''lovchi', 37.2242, 67.2783, 68, True, 22, 'Harakatlanmoqda 🟢', 'N. Tojiyev', False),
    ('YUK-303', 'Tranzit Konteyner', 'freight', 'Nukus - Buxoro', 'Konteynerlar', 42.4647, 59.6038, 60, True, 8, 'Harakatlanmoqda 🟢', 'J. Rasulov', False)
]

@app.on_event("startup")
async def startup():
    global db_pool
    try:
        db_pool = await asyncpg.create_pool(DATABASE_URL)
        print("✅ PostgreSQL Bazasiga muvaffaqiyatli ulandi!")
        
        async with db_pool.acquire() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS trains (
                    id VARCHAR(50) PRIMARY KEY,
                    name VARCHAR(100),
                    type VARCHAR(50),
                    route VARCHAR(100),
                    cargo_type VARCHAR(100),
                    latitude DOUBLE PRECISION,
                    longitude DOUBLE PRECISION,
                    speed INT,
                    is_moving BOOLEAN,
                    risk_level INT,
                    status VARCHAR(100),
                    driver VARCHAR(100),
                    emergency BOOLEAN,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            
            # Eski ma'lumotlarni o'chirib 10 ta poyezdni qayta joylaymiz
            await conn.execute("TRUNCATE TABLE trains RESTART IDENTITY;")
            for t in INITIAL_TRAINS:
                await conn.execute("""
                    INSERT INTO trains (id, name, type, route, cargo_type, latitude, longitude, speed, is_moving, risk_level, status, driver, emergency)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13);
                """, *t)
            print("✅ 10 ta poyezd bazaga to'liq yuklandi!")

    except Exception as e:
        print(f"❌ Bazaga ulanishda xatolik: {e}")

@app.on_event("shutdown")
async def shutdown():
    if db_pool:
        await db_pool.close()

@app.get("/")
async def get():
    with open("index.html", "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())

async def fetch_trains_from_db():
    if not db_pool:
        return []
    try:
        async with db_pool.acquire() as conn:
            rows = await conn.fetch("SELECT * FROM trains ORDER BY id ASC;")
            result = []
            for row in rows:
                d = dict(row)
                d['lat'] = d['latitude']
                d['lng'] = d['longitude']
                result.append(d)
            return result
    except Exception as e:
        print(f"❌ Ma'lumotlarni olishda xatolik: {e}")
        return []

async def update_train_positions_in_db():
    if not db_pool:
        return
    try:
        async with db_pool.acquire() as conn:
            trains = await conn.fetch("SELECT id, latitude, longitude, is_moving, emergency, type, route FROM trains")
            for train in trains:
                if train["is_moving"] and not train["emergency"]:
                    lat = train["latitude"]
                    lng = train["longitude"]
                    t_id = train["id"]
                    route_text = train["route"]
                    
                    # Relslar bo'ylab aniq va kichik qadamlar
                    step = 0.0008 if train["type"] == "high_speed" else 0.0004
                    
                    # Aniq magistral yo'nalishlar bo'yicha rels ustida siljitish
                    if "Toshkent" in route_text and ("Samarqand" in route_text or "Buxoro" in route_text or "Qarshi" in route_text):
                        # Toshkentdan janubi-g'arbga (Samarqand/Buxoro/Qarshi tomon relslar)
                        new_lng = lng + step
                        new_lat = lat - (step * 0.35)
                    elif "Buxoro" in route_text and "Toshkent" in route_text:
                        # Teskari yo'nalish
                        new_lng = lng - step
                        new_lat = lat + (step * 0.35)
                    elif "Farg'ona" in route_text or "Marg'ilon" in route_text or "Andijon" in route_text:
                        # Vodiy yo'nalishidagi relslar
                        new_lng = lng + step
                        new_lat = lat + (step * 0.15)
                    else:
                        # Umumiy temir yo'l koridori
                        new_lng = lng + step
                        new_lat = lat + (step * 0.2)

                    # Agar poyezd oxirgi nuqtaga yetsa yoki relsdan chiqib ketish xavfi bo'lsa, Toshkent bekatiga qaytarib relsga qo'yamiz
                    if new_lng > 73.0 or new_lat > 43.0 or new_lat < 37.0:
                        new_lat = 41.2995
                        new_lng = 69.2401

                    new_speed = random.randint(160, 220) if train["type"] == "high_speed" else random.randint(55, 85)
                    
                    await conn.execute("""
                        UPDATE trains 
                        SET latitude = $1, longitude = $2, speed = $3,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = $4
                    """, new_lat, new_lng, new_speed, t_id)
    except Exception as e:
        print(f"❌ Koordinatalarni yangilashda xatolik: {e}")

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            await update_train_positions_in_db()
            trains_data = await fetch_trains_from_db()
            await websocket.send_text(json.dumps(trains_data, default=str))
            await asyncio.sleep(2)
    except WebSocketDisconnect:
        print("Mijoz ulanishni uzdi")
    except Exception as e:
        print(f"WebSocket xatoligi: {e}")

@app.post("/trigger-emergency/{train_id}")
async def trigger_emergency(train_id: str):
    if not db_pool:
        return {"status": "error", "message": "Baza ulanmagan"}
    async with db_pool.acquire() as conn:
        await conn.execute("""
            UPDATE trains
            SET emergency = true, is_moving = false, speed = 0, risk_level = 99,
                status = '🚨 FAVQULODDA AVARIYA / TO''XTASH!'
            WHERE id = $1
        """, train_id)
    return {"status": "success", "message": "Avariya holati saqlandi"}

@app.post("/reset-emergency/{train_id}")
async def reset_emergency(train_id: str):
    if not db_pool:
        return {"status": "error", "message": "Baza ulanmagan"}
    async with db_pool.acquire() as conn:
        await conn.execute("""
            UPDATE trains
            SET emergency = false, is_moving = true, speed = 60, risk_level = 10,
                status = 'Harakatlanmoqda 🟢'
            WHERE id = $1
        """, train_id)
    return {"status": "success", "message": "Xavf bekor qilindi"}



from pydantic import BaseModel

class DispatchCalcInput(BaseModel):
    train_type: str        # "passenger", "high_speed", "freight", "oil_cistern", "chemical"
    wagons_count: int      # Shikastlangan/yonayotgan vagonlar soni
    incident_type: str     # "fire", "derailment", "leakage", "collision"
    near_population: bool  # Aholi punktiga yaqinmi?
    in_tunnel_or_bridge: bool  # Tonnel yoki ko'prikdami?

@app.post("/calculate-forces")
async def calculate_forces(data: DispatchCalcInput):
    # Asosiy hisob-kitob koeffitsientlari
    fire_trucks = 2          # Asosiy yong'in o'chirish avtosisternalari (AC)
    rescue_units = 1         # Qutqaruv bo'linmalari (AQ)
    foam_trucks = 0          # Ko'pikli o'chirish avtomobili
    chemical_units = 0       # Kimyoviy-radiatsion himoya (RKhBZ)
    ambulances = 1           # Tez tibbiy yordam brigadasi
    recovery_train = False   # Avariya-tiklash poyezdi
    fire_train = False       # O't o'chirish poyezdi
    call_rank = "1-chaqiruv"

    # 1. Vagonlar soniga qarab kuchlarni ko'paytirish
    fire_trucks += max(0, (data.wagons_count - 1) * 2)
    rescue_units += max(0, (data.wagons_count - 1) // 2)

    # 2. Poyezd / yuk turiga qarab maxsus texnika qo'shish
    if data.train_type in ["passenger", "high_speed"]:
        ambulances += data.wagons_count * 2
        rescue_units += 2
    elif data.train_type == "oil_cistern":
        foam_trucks = max(2, data.wagons_count)
        fire_trucks += 2
        fire_train = True
    elif data.train_type == "chemical":
        chemical_units = 2
        ambulances += 2
        fire_trucks += 1

    # 3. Hodisa turiga qarab qo'shimcha vositalar
    if data.incident_type in ["derailment", "collision"]:
        recovery_train = True
        rescue_units += 2
    if data.incident_type == "fire" and data.wagons_count >= 2:
        fire_train = True

    # 4. Hudud murakkabligi (aholi punkti, tonnel/ko'prik)
    if data.near_population:
        fire_trucks += 2
        ambulances += 2
    if data.in_tunnel_or_bridge:
        rescue_units += 2
        fire_trucks += 2

    # 5. Chaqiruv darajasini (Rangi) aniqlash
    total_units = fire_trucks + rescue_units + foam_trucks + chemical_units
    if total_units >= 12 or data.train_type in ["oil_cistern", "chemical"] and data.wagons_count >= 2:
        call_rank = "3-chaqiruv (Yuqori xavf / Kuchaytirilgan)"
    elif total_units >= 6 or data.wagons_count >= 2:
        call_rank = "2-chaqiruv (Kuchaytirilgan tarkib)"

    personnel_count = (fire_trucks * 5) + (rescue_units * 4) + (foam_trucks * 4) + (chemical_units * 4)

    return {
        "call_rank": call_rank,
        "fire_trucks": fire_trucks,
        "rescue_units": rescue_units,
        "foam_trucks": foam_trucks,
        "chemical_units": chemical_units,
        "ambulances": ambulances,
        "fire_train": "Talab etiladi ✅" if fire_train else "Shart emas",
        "recovery_train": "Talab etiladi ✅" if recovery_train else "Shart emas",
        "personnel_count": personnel_count
    }
