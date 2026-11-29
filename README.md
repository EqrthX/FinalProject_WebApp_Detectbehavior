# 🎓 FinalProject — WebApp Detect Behavior

> **เว็บแอปพลิเคชันตรวจจับพฤติกรรมผู้เรียนในห้องเรียน แบบ Real-time ด้วย YOLOv8**
> 
> 🌐 **Live Website (Frontend):** [https://final-project-web-app-detectbehavio.vercel.app/](https://final-project-web-app-detectbehavio.vercel.app/)

![Python](https://img.shields.io/badge/Python-3.11.9-blue?logo=python)
![Node.js](https://img.shields.io/badge/Node.js-24.x-green?logo=node.js)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-teal?logo=fastapi)
![React](https://img.shields.io/badge/React-19-61dafb?logo=react)
![Supabase](https://img.shields.io/badge/Database-Supabase-3ecf8e?logo=supabase)

---

## 📌 ภาพรวมโปรเจกต์

ระบบนี้ช่วยให้อาจารย์สามารถ **ตรวจสอบความตั้งใจของนักเรียน** ผ่านกล้องเว็บแคมในห้องเรียนแบบ Real-time โดยใช้ AI วิเคราะห์พฤติกรรม 4 ประเภท ได้แก่:

| พฤติกรรม | ความหมาย |
|---|---|
| 👀 Looking at the board | มองกระดาน (ตั้งใจเรียน) |
| ✍️ Looking down to write | จดเลคเชอร์ (ตั้งใจเรียน) |
| 😶 Looking Away | หันหน้าออก |
| 📱 Using Phone | เล่นโทรศัพท์ |

---

## 🏗️ Tech Stack

| ส่วน | เทคโนโลยี |
|---|---|
| **Frontend** | React 19, Vite, TailwindCSS 4, Ant Design |
| **Backend** | Python 3.11, FastAPI, WebSocket |
| **AI Model** | YOLOv8 (Ultralytics) + ByteTrack |
| **Database** | Supabase (PostgreSQL) |
| **Real-time** | WebSocket (ภาพสด + สรุปผล) |

---

## 📁 โครงสร้างโปรเจกต์

```
FinalProject_WebApp_Detectbehavior/
├── client/                        # Frontend (React + Vite)
│   └── src/
│       ├── pages/
│       │   ├── LoginPage.jsx
│       │   ├── user/              # หน้าสำหรับอาจารย์
│       │   └── admin/             # หน้าสำหรับแอดมิน
│       └── components/
│
├── server/                        # Backend (FastAPI)
│   ├── main.py                    # Entry point
│   ├── core/
│   │   └── camera_thread.py       # Core: YOLOv8 + Threading
│   ├── routes/
│   │   ├── camera/
│   │   │   ├── rest.py            # REST APIs (list/start/stop/close)
│   │   │   └── websocket.py       # WebSocket (stream ภาพ + summary)
│   │   ├── auth_route.py          # Login
│   │   └── admin_route.py         # Admin management
│   ├── config/
│   │   └── bn_supabase.py         # Supabase connection
│   └── utils/
│       ├── auth.py                # JWT Token verification
│       ├── json_buffer.py         # Local buffer ก่อนบันทึก DB
│       └── model_loader.py        # โหลด YOLO model path
│
├── scripts/                       # โฟลเดอร์รวมสคริปต์ทดสอบ วิเคราะห์ และประเมินผล (เช่น classroom.py, sum_log.py)
└── datasetnew_boundingbox/        # โฟลเดอร์เก็บ Model weights (best.pt)
```

---

## ✅ ความต้องการของระบบ (Prerequisites)

ก่อนเริ่ม ให้ตรวจสอบว่าได้ติดตั้งโปรแกรมต่อไปนี้แล้ว:

- **Python 3.11.9** → [ดาวน์โหลดที่นี่](https://www.python.org/downloads/release/python-3119/)
- **Node.js 24.x** → [ดาวน์โหลดที่นี่](https://nodejs.org/en)
- **Git** → [ดาวน์โหลดที่นี่](https://git-scm.com/)
- **กล้องเว็บแคม (USB)** ต่ออยู่กับเครื่อง

---

## 🛠️ ขั้นตอนการติดตั้ง

### 1️⃣ Clone โปรเจกต์

```bash
git clone https://github.com/EqrthX/FinalProject_WebApp_Detectbehavior.git
cd FinalProject_WebApp_Detectbehavior
```

---

### 2️⃣ ตั้งค่า Backend (Python / FastAPI)

**สร้าง Virtual Environment ด้วย Python 3.11:**

```bash
py -3.11 -m venv venv
```

**เปิดใช้งาน Virtual Environment:**

```bash
# Windows
.\venv\Scripts\activate

# Mac / Linux
source venv/bin/activate
```

**ติดตั้ง Dependencies:**

```bash
# สำหรับเครื่องที่มี GPU (CUDA)
pip install -r requirement_gpu.txt

# สำหรับเครื่องที่ใช้ CPU ทั่วไป
pip install -r requirement_cpu.txt
```

**ตั้งค่าไฟล์ `.env` ของ Backend:**

สร้างไฟล์ `server/.env` แล้วใส่ค่าต่อไปนี้:

```env
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-anon-key
SUPABASE_SERVICE_KEY=your-service-role-key

# โดเมน Frontend ที่อนุญาตให้เรียก API (คั่นด้วยจุลภาค) ค่าเริ่มต้นคือ localhost:5173
ALLOWED_ORIGINS=http://localhost:5173
# ตั้งเป็น true เมื่อ Backend อยู่หลัง HTTPS (เช่น Cloudflare Tunnel)
COOKIE_SECURE=false
```

> **หมายเหตุ:** ค่า Supabase หาได้จาก Supabase Dashboard → Settings → API

---

### 3️⃣ ตั้งค่า Frontend (React / Vite)

**ติดตั้ง Node Dependencies:**

```bash
cd client
npm install
```

**ตั้งค่าไฟล์ `.env` ของ Frontend:**

สร้างไฟล์ `client/.env` แล้วใส่ค่าต่อไปนี้:

```env
VITE_API_BASE=http://localhost:8000/api
VITE_SUPABASE_URL_CLIENT=https://your-project.supabase.co
VITE_SUPABASE_KEY_CLIENT=your-anon-key
```

---

## 🚀 วิธีรันโปรเจกต์

ต้องเปิด **Terminal 2 หน้าต่าง** พร้อมกัน:

**Terminal 1 — รัน Backend:**

```bash
# ตรวจสอบว่าเปิด venv แล้ว
.\venv\Scripts\activate  # Windows

cd server
uvicorn main:app --reload --port 8000
```

Backend จะรันที่ → `http://localhost:8000`

**Terminal 2 — รัน Frontend:**

```bash
cd client
npm run dev
```

Frontend จะรันที่ → `http://localhost:5173`

---

## 🌐 การ Deploy (แชร์ให้คนอื่นใช้งาน)

### ต้องใช้ Cloudflare Tunnel ไหม?

| วิธีใช้งาน | ต้องใช้ Tunnel ไหม |
|---|---|
| รันทุกอย่างบนเครื่องตัวเอง (`localhost:5173` + `localhost:8000`) | ❌ ไม่ต้อง |
| เปิดจากเครื่องอื่นในวง LAN/Wi-Fi เดียวกัน | ❌ ไม่ต้อง ใช้ IP เครื่อง เช่น `http://192.168.1.10:8000/api` |
| ใช้ Frontend บน **Vercel** (เว็บ Live) | ✅ **ต้องมี** Backend ที่เป็น URL สาธารณะแบบ **HTTPS** |

เหตุผล: Frontend บน Vercel รันใน browser ของผู้ใช้แต่ละคน จึงเรียก `localhost` ของเครื่องเราไม่ได้
และหน้าเว็บ HTTPS เรียก API ที่เป็น `http://` ไม่ได้ (browser บล็อก mixed content)
Cloudflare Tunnel เป็นวิธีฟรีที่ให้ URL แบบ HTTPS กับ Backend ที่รันอยู่บนเครื่องที่ต่อกล้อง
(ถ้าย้าย Backend ไปอยู่บน server ที่มี HTTPS อยู่แล้ว ก็ไม่ต้องใช้ Tunnel)

> ⚠️ เครื่องที่ต่อกล้อง USB ยังเป็น server อยู่ และต้องเปิดเครื่องทิ้งไว้ตลอดเวลาที่ใช้งาน

### ขั้นตอน (Quick Tunnel — ไม่ต้องมีบัญชี / โดเมน)

**1. รัน Backend ตามปกติ** (ดูหัวข้อ "วิธีรันโปรเจกต์") ที่ port `8000`

**2. ติดตั้งและเปิด Tunnel ใน Terminal ใหม่:**

```bash
winget install --id Cloudflare.cloudflared
cloudflared tunnel --url http://localhost:8000
# จะได้ URL เช่น: https://xxxx.trycloudflare.com
```

**3. ตั้งค่า Environment Variable ของ Frontend** ใน Vercel → Project → Settings → Environment Variables

```env
VITE_API_BASE=https://xxxx.trycloudflare.com/api
VITE_SUPABASE_URL_CLIENT=https://your-project.supabase.co
VITE_SUPABASE_KEY_CLIENT=your-anon-key
```

**4. อนุญาตโดเมน Vercel ฝั่ง Backend** ใน `server/.env` แล้วรีสตาร์ท Backend

```env
ALLOWED_ORIGINS=http://localhost:5173,https://your-app.vercel.app
COOKIE_SECURE=true
```

ถ้าไม่ใส่ โดเมน Vercel จะโดน CORS บล็อก

**5. กด Redeploy บน Vercel** — ค่า `VITE_*` ถูกฝังตอน build ถ้าแก้แล้วไม่ redeploy จะยังใช้ URL เก่า

WebSocket ไม่ต้องตั้งแยก: Frontend แปลง `https://` เป็น `wss://` ให้อัตโนมัติ และ Cloudflare Tunnel รองรับ WebSocket

### ข้อจำกัดของ Quick Tunnel

- **URL เปลี่ยนทุกครั้งที่รัน `cloudflared` ใหม่** → ต้องแก้ `VITE_API_BASE` และ redeploy Vercel ทุกครั้ง
- ถ้าต้องการ URL คงที่ ให้ใช้ **Named Tunnel** (ฟรี แต่ต้องมีบัญชี Cloudflare และโดเมนที่ผูกกับ Cloudflare)
  ดูวิธีที่ [Cloudflare Tunnel docs](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/)
- Quick Tunnel เหมาะกับการ demo / ทดสอบ ไม่ควรใช้เป็น production

---

## 👥 บทบาทของผู้ใช้ (Roles)

| Role | ความสามารถ |
|---|---|
| **อาจารย์ (Teacher)** | เปิดกล้อง, เริ่มตรวจจับ, ดูสรุปผลการสอน |
| **แอดมิน (Admin)** | จัดการข้อมูลอาจารย์, วิชา, ตารางสอน |

---

## ⚠️ หมายเหตุสำคัญ

- Model weights (`best.pt`) ต้องอยู่ใน `datasetnew_boundingbox/datasetnew_boundingbox/detect/train/weights/best.pt`
- กล้อง USB ต้องต่ออยู่กับเครื่องที่รัน Backend เท่านั้น (Backend ใช้ `cv2.VideoCapture` เปิดกล้องของเครื่องตัวเอง จึงยกไปรันบน cloud ตรง ๆ ไม่ได้)
- ข้อมูลจะถูก Buffer ไว้ใน `server/jsonlogs/` และอัปโหลดไป Supabase เมื่อกด "จบการตรวจจับ"

---

## 👥 สมาชิกผู้พัฒนา (Credits)

- **Nontprawitch**
- **Chaianun**
- **Chanidapha**

