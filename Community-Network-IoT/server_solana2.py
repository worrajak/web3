import firebase_admin
from firebase_admin import credentials, db
import time
import json
import os
import threading
from solana.rpc.api import Client
from solana.transaction import Transaction
from solders.system_program import TransferParams, transfer
from solders.pubkey import Pubkey
from solders.keypair import Keypair

# ======================================================
# ⚙️ USER CONFIGURATION
# ======================================================

SOLANA_RPC = "https://api.devnet.solana.com"
SENDER_PRIVATE_KEY_BASE58 = "2PDUczwRfBDjJt2MrZm8pWqeYjgkBJc845nbMaVcJtJrHfTv3nmw8e8evwcwEVPwoYF54dabaYLz1fDeBcRqAjye"
FIREBASE_KEY_PATH = "firebase-key.json"
FIREBASE_DB_URL = "https://iot-blockchain-4d487-default-rtdb.firebaseio.com/"

# Path ใน Firebase
FIREBASE_DATA_PATH = "community_data"
FIREBASE_REGISTRY_PATH = "node_registry"

# 🔥 ตัวแปรทะเบียน Node (รอรับจาก Firebase)
NODE_REGISTRY = {}

# --- กติกาการจ่ายเงิน ---
ALLOWED_OFFLINE_SEC = 150     # 🔥 ปรับเป็น 150 วินาที ตามที่ขอครับ

UPTIME_TARGET_SEC = 180       # 3 นาทีแจก Uptime
UPTIME_REWARD_OWNER = 0.001   # เจ้าของ
UPTIME_REWARD_CARETAKER = 0.001 # คนดูแล

DATA_COUNT_TARGET = 10        # 10 ครั้งแจก Data Count
DATA_COUNT_REWARD = 0.0001    

# ======================================================
# 🚀 SYSTEM INIT
# ======================================================
print("--- DePIN Server (Clean Version) Starting ---")

# 1. Connect Solana
try:
    solana_client = Client(SOLANA_RPC)
    sender_keypair = Keypair.from_base58_string(SENDER_PRIVATE_KEY_BASE58)
    bal = solana_client.get_balance(sender_keypair.pubkey()).value
    print(f"✅ Solana Ready! Bal: {bal/1e9:.4f} SOL")
    print(f"   Wallet: {sender_keypair.pubkey()}")
except Exception as e:
    print(f"❌ Solana Error: {e}")
    exit()

# 2. Connect Firebase
if not firebase_admin._apps:
    cred = credentials.Certificate(FIREBASE_KEY_PATH)
    firebase_admin.initialize_app(cred, {'databaseURL': FIREBASE_DB_URL})

# 3. State Management
STATE_FILE = "node_state_sol.json"
node_stats = {}

def load_state():
    global node_stats
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, 'r') as f: node_stats = json.load(f)
        except: pass

def save_state():
    try:
        with open(STATE_FILE, 'w') as f: json.dump(node_stats, f)
    except: pass

load_state()

# ======================================================
# 🔄 REGISTRY MANAGER (ดึงข้อมูลจาก Firebase)
# ======================================================
def update_local_registry(event):
    global NODE_REGISTRY
    try:
        data = db.reference(FIREBASE_REGISTRY_PATH).get()
        if data:
            NODE_REGISTRY = data
            print(f"🔄 Registry Updated: {len(NODE_REGISTRY)} Nodes")
        else:
            NODE_REGISTRY = {}
            print("⚠️ Registry is empty!")
    except Exception as e:
        print(f"Registry Update Error: {e}")

# ดึงครั้งแรกทันที
update_local_registry(None)
# เฝ้าดูการเปลี่ยนแปลง
db.reference(FIREBASE_REGISTRY_PATH).listen(update_local_registry)

# ======================================================
# 💸 SOLANA FUNCTIONS
# ======================================================

def send_sol(to_address_str, amount_sol, reason="Reward"):
    try:
        # เช็คความถูกต้องของ Address
        if not to_address_str or len(to_address_str) < 10: return False
        
        to_pubkey = Pubkey.from_string(to_address_str)
        lamports = int(amount_sol * 1_000_000_000)
        
        # สร้าง Transaction
        tx = Transaction().add(transfer(TransferParams(
            from_pubkey=sender_keypair.pubkey(), 
            to_pubkey=to_pubkey, 
            lamports=lamports
        )))
        
        # ดึง Blockhash ล่าสุด
        tx.recent_blockhash = solana_client.get_latest_blockhash().value.blockhash
        
        # เซ็นชื่อและส่ง
        tx.sign(sender_keypair)
        sig = solana_client.send_raw_transaction(tx.serialize()).value
        
        print(f"💸 [PAID] {amount_sol} SOL -> {to_address_str[:4]}... ({reason})")
        # print(f"   Sig: {sig}") # เปิดบรรทัดนี้ถ้าอยากดู Signature
        return True
    except Exception as e:
        print(f"❌ Pay Error ({reason}): {e}")
        return False

def send_sol_async(to_addr, amount, reason):
    # แยก Thread เพื่อไม่ให้ Server หลักค้างตอนโอนเงิน
    threading.Thread(target=send_sol, args=(to_addr, amount, reason)).start()

# ======================================================
# 🧠 CORE LOGIC
# ======================================================

def process_logic(device_id, raw_data):
    current_time = time.time()
    
    # ถ้าไม่อยู่ในทะเบียน (จาก Firebase) ให้ข้าม
    if device_id not in NODE_REGISTRY: 
        # print(f"🚫 Ignore: {device_id}") 
        return
        
    info = NODE_REGISTRY[device_id]
    
    if device_id not in node_stats:
        node_stats[device_id] = { 
            "last_seen": current_time, 
            "uptime_start": current_time, 
            "data_count": 0 
        }
    stats = node_stats[device_id]
    
    # --- 1. Data Count Logic ---
    stats["data_count"] = stats.get("data_count", 0) + 1
    
    if stats["data_count"] >= DATA_COUNT_TARGET:
        print(f"📦 {device_id} Data Target! Paying Owner...")
        send_sol_async(info['owner_wallet'], DATA_COUNT_REWARD, "Data Bonus")
        stats["data_count"] = 0
        save_state()
    else:
        # แสดงผลนับจำนวน (ถ้าไม่อยากให้รกหน้าจอ คอมเมนต์บรรทัดนี้ได้)
        print(f"📦 {device_id} Count: {stats['data_count']}/{DATA_COUNT_TARGET}")

    # --- 2. Uptime Logic ---
    gap = current_time - stats["last_seen"]
    
    if gap > ALLOWED_OFFLINE_SEC:
        print(f"💀 {device_id} Offline > {ALLOWED_OFFLINE_SEC}s -> Reset Streak.")
        stats["uptime_start"] = current_time
    else:
        uptime = current_time - stats["uptime_start"]
        
        if uptime >= UPTIME_TARGET_SEC:
            print(f"🏆 {device_id} Uptime Jackpot! Paying Team...")
            
            # จ่าย Owner
            send_sol_async(info['owner_wallet'], UPTIME_REWARD_OWNER, "Uptime Owner")
            
            # จ่าย Caretaker (หน่วงเวลา 0.5 วิ กัน Transaction ชน)
            threading.Timer(0.5, send_sol_async, args=[info['caretaker_wallet'], UPTIME_REWARD_CARETAKER, "Uptime Caretaker"]).start()
            
            stats["uptime_start"] = current_time
            save_state()

    stats["last_seen"] = current_time
    
    # Save State ทุก 1 นาที
    if int(current_time) % 60 == 0: 
        save_state()

# ======================================================
# 👂 DATA LISTENER
# ======================================================
def on_data_update(event):
    if event.event_type == 'put' and event.data:
        data = event.data
        if isinstance(data, dict) and 'device_id' in data:
            process_logic(data['device_id'], data.get('raw_data', ''))

print(f"👀 Watching Sensors & Registry ({ALLOWED_OFFLINE_SEC}s timeout)...")
try:
    db.reference(FIREBASE_DATA_PATH).listen(on_data_update)
except Exception as e: print(f"Listener Error: {e}")

while True: time.sleep(10)