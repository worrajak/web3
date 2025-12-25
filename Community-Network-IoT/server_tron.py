import firebase_admin
from firebase_admin import credentials, db
import time
import json
import os
import threading
from tronpy import Tron
from tronpy.keys import PrivateKey

# ======================================================
# ⚙️ 1. USER CONFIGURATION (TRON VERSION)
# ======================================================

# 🔥 เปลี่ยน Private Key เป็นของ Tron (Hex String) 
# หาได้ใน TronLink -> Export Account -> Private Key
SENDER_PRIVATE_KEY_HEX = "d31151f528d787e3da417f1104776421afc52e47781fb11bbb4b4e8c11dff263" 

# เชื่อมต่อ Tron Nile Testnet
client = Tron(network='nile')

FIREBASE_KEY_PATH = "firebase-key.json"
FIREBASE_DB_URL = "https://iot-blockchain-4d487-default-rtdb.firebaseio.com/"

FIREBASE_DATA_PATH = "community_data"
FIREBASE_NODE_REGISTRY_PATH = "node_registry"
FIREBASE_GW_REGISTRY_PATH = "gateway_registry"

# --- กติกาการจ่ายเงิน (หน่วย TRX) ---
ALLOWED_OFFLINE_SEC = 150

# นับครบ 10 ครั้ง
DATA_COUNT_TARGET = 10        
DATA_COUNT_REWARD_NODE = 1.5      # 1.5 TRX
DATA_COUNT_REWARD_GW = 0.5        # 0.5 TRX

# ออนไลน์ครบ 3 นาที
UPTIME_TARGET_SEC = 180       
UPTIME_REWARD_OWNER = 2.0         # 2.0 TRX
UPTIME_REWARD_CARETAKER = 1.0     # 1.0 TRX

# ======================================================
# 🚀 2. SYSTEM INIT
# ======================================================
print("--- DePIN Server (TRON Version) Starting ---")

try:
    sender_key = PrivateKey(bytes.fromhex(SENDER_PRIVATE_KEY_HEX))
    my_address = sender_key.public_key.to_base58check_address()
    bal = client.get_account_balance(my_address)
    print(f"✅ TRON Ready! Address: {my_address}")
    print(f"   Balance: {bal} TRX")
except Exception as e:
    print(f"❌ TRON Init Error: {e}")
    exit()

if not firebase_admin._apps:
    cred = credentials.Certificate(FIREBASE_KEY_PATH)
    firebase_admin.initialize_app(cred, {'databaseURL': FIREBASE_DB_URL})

STATE_FILE = "node_state_tron.json"
node_stats = {}
NODE_REGISTRY = {}
GATEWAY_REGISTRY = {} 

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
# 🔄 3. REGISTRY MANAGER
# ======================================================
def update_node_registry(event):
    global NODE_REGISTRY
    try:
        data = db.reference(FIREBASE_NODE_REGISTRY_PATH).get()
        NODE_REGISTRY = data if data else {}
        print(f"🔄 Registry Updated: {len(NODE_REGISTRY)} Nodes")
    except: pass

def update_gateway_registry(event):
    global GATEWAY_REGISTRY
    try:
        data = db.reference(FIREBASE_GW_REGISTRY_PATH).get()
        GATEWAY_REGISTRY = data if data else {}
        print(f"📡 GW Registry Updated: {len(GATEWAY_REGISTRY)} GWs")
    except: pass

update_node_registry(None)
db.reference(FIREBASE_NODE_REGISTRY_PATH).listen(update_node_registry)
update_gateway_registry(None)
db.reference(FIREBASE_GW_REGISTRY_PATH).listen(update_gateway_registry)

# ======================================================
# 💸 4. TRON FUNCTIONS (หัวใจสำคัญที่เปลี่ยนไป)
# ======================================================

def send_trx(to_address_str, amount_trx, reason="Reward"):
    try:
        if not to_address_str or not to_address_str.startswith("T"): 
            print(f"❌ Invalid TRX Address: {to_address_str}")
            return False
        
        # 1. สร้าง Transaction
        txn = (
            client.trx.transfer(sender_key.public_key.to_base58check_address(), to_address_str, int(amount_trx * 1_000_000))
            .memo(reason) # ใส่เหตุผลลงไปใน Memo ได้เลย (เท่กว่า Solana)
            .build()
            .sign(sender_key)
        )
        
        # 2. ส่ง (Broadcast)
        result = txn.broadcast()
        txid = result['txid']
        
        # 3. รอผล (Optional: ปกติ Tron เร็ว ไม่ต้องรอก็ได้ แต่เพื่อความชัวร์)
        # ret = result.wait() 
        
        print(f"💸 [PAID] {amount_trx} TRX -> {to_address_str[:6]}... (TX: {txid})")
        return True
    except Exception as e:
        print(f"❌ Pay Error ({reason}): {e}")
        return False

def send_trx_async(to_addr, amount, reason):
    threading.Thread(target=send_trx, args=(to_addr, amount, reason)).start()

# ======================================================
# 🧠 5. CORE LOGIC (เหมือนเดิม 99%)
# ======================================================

def process_logic(device_id, raw_data_str, full_data):
    current_time = time.time()
    
    # Check Registry
    if device_id not in NODE_REGISTRY: return
    node_info = NODE_REGISTRY[device_id]
    
    # Parse Packet ID for Deduplication
    try:
        current_packet_id = int(raw_data_str.split('|')[-1])
    except: return

    if device_id not in node_stats:
        node_stats[device_id] = { "last_seen": current_time, "uptime_start": current_time, "data_count": 0, "last_packet_id": 0 }
    stats = node_stats[device_id]
    
    # Deduplication Logic
    if current_packet_id <= stats["last_packet_id"]:
        return # ข้อมูลซ้ำ
    stats["last_packet_id"] = current_packet_id
    
    # --- Logic A: Count Reward ---
    stats["data_count"] += 1
    if stats["data_count"] >= DATA_COUNT_TARGET:
        print(f"📦 {device_id} Target Reached!")
        
        # จ่าย Node Owner (TRX)
        send_trx_async(node_info.get('owner_wallet'), DATA_COUNT_REWARD_NODE, "Node Data")
        
        # จ่าย Gateway (TRX)
        gw_id = full_data.get('gateway_id')
        if gw_id and gw_id in GATEWAY_REGISTRY:
            send_trx_async(GATEWAY_REGISTRY[gw_id]['wallet'], DATA_COUNT_REWARD_GW, "Gateway Fee")
            
        stats["data_count"] = 0
        save_state()

    # --- Logic B: Uptime Reward ---
    gap = current_time - stats["last_seen"]
    if gap > ALLOWED_OFFLINE_SEC:
        stats["uptime_start"] = current_time
    else:
        if current_time - stats["uptime_start"] >= UPTIME_TARGET_SEC:
            print(f"🏆 {device_id} Uptime Reached!")
            send_trx_async(node_info.get('owner_wallet'), UPTIME_REWARD_OWNER, "Uptime Owner")
            threading.Timer(1.0, send_trx_async, args=[node_info.get('caretaker_wallet'), UPTIME_REWARD_CARETAKER, "Uptime Caretaker"]).start()
            
            stats["uptime_start"] = current_time
            save_state()

    stats["last_seen"] = current_time
    if int(current_time) % 60 == 0: save_state()

# ======================================================
# 👂 6. DATA LISTENER
# ======================================================
def on_data_update(event):
    if event.event_type == 'put' and event.data:
        data = event.data
        if isinstance(data, dict) and 'device_id' in data:
            process_logic(data['device_id'], data.get('raw_data', ''), data)

print(f"👀 Watching Sensors on TRON Network...")
try:
    db.reference(FIREBASE_DATA_PATH).listen(on_data_update)
except Exception as e: print(f"Listener Error: {e}")

while True: time.sleep(10)