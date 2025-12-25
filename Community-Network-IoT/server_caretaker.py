import firebase_admin
from firebase_admin import credentials, db
import time
import json
import os
import threading
from datetime import datetime

# --- Solana Libraries ---
from solana.rpc.api import Client
from solana.transaction import Transaction
from solders.system_program import TransferParams, transfer
from solders.pubkey import Pubkey
from solders.keypair import Keypair

# ======================================================
# ⚙️ USER CONFIGURATION
# ======================================================

SOLANA_RPC = "https://api.devnet.solana.com"
# ⚠️ ใส่ Private Key ของคนจ่ายเงิน (กองทุนกลาง)
SENDER_PRIVATE_KEY_BASE58 = "2PDUczwRfBDjJt2MrZm8pWqeYjgkBJc845nbMaVcJtJrHfTv3nmw8e8evwcwEVPwoYF54dabaYLz1fDeBcRqAjye"

FIREBASE_KEY_PATH = "firebase-key.json"
FIREBASE_DB_URL = "https://iot-blockchain-4d487-default-rtdb.firebaseio.com/"
FIREBASE_WATCH_PATH = "community_data"

# ทะเบียน Node (ต้องใส่กระเป๋าให้ครบทั้ง 2 คน)
NODE_REGISTRY = {
    "WX_001": {
        "owner_wallet": "ouU9ytdHoatHqV4VW17R1eTwNrn2mx767dYzjRCvkDS",
        "caretaker_wallet": "5bwKYzDBzo8FBtpmhfv3vLFR1G3FBf7LvDvhhWrwp9kK",
        "name": "Weather Station A"
    },
    "FM_A99": {
        "owner_wallet": "7tLYL3FbxdTgpVS3ocC4tXcUKBpxVRThdBKxWbWkY2Ec",
        "caretaker_wallet": "6vfDWaTXQ6uV56kg4jtPctEJEeDCL24dMhUpGcptGGRq",
        "name": "Smart Farm B"
    }
}

# --- กติกาการจ่ายเงิน ---
ALLOWED_OFFLINE_SEC = 150      # เน็ตหลุดเกิน 30 วิ = รีเซ็ต

# 1. รางวัล Uptime (ความเสถียร)
UPTIME_TARGET_SEC = 180       # ครบ 3 นาที แจก!
UPTIME_REWARD_OWNER = 0.001   # เจ้าของได้ 0.001
UPTIME_REWARD_CARETAKER = 0.001 # 🔥 คนดูแลได้ 0.0005 (ค่าเฝ้า)

# 2. รางวัล Data Count (ขยันส่ง)
DATA_COUNT_TARGET = 10        # ส่งครบ 10 ครั้ง แจก!
DATA_COUNT_REWARD = 0.00001    # อันนี้อาจจะให้แค่เจ้าของ หรือแบ่งก็ได้ (ในที่นี้ให้เจ้าของก่อน)

# ======================================================
# 🚀 SYSTEM INIT
# ======================================================
print("--- DePIN Server (Caretaker Payment Enabled) ---")

try:
    solana_client = Client(SOLANA_RPC)
    sender_keypair = Keypair.from_base58_string(SENDER_PRIVATE_KEY_BASE58)
    balance = solana_client.get_balance(sender_keypair.pubkey()).value
    print(f"✅ Solana Connected! Fund: {balance / 1e9:.4f} SOL")
except Exception as e:
    print(f"❌ Solana Init Error: {e}")
    exit()

if not firebase_admin._apps:
    cred = credentials.Certificate(FIREBASE_KEY_PATH)
    firebase_admin.initialize_app(cred, {'databaseURL': FIREBASE_DB_URL})
    print("✅ Firebase Connected!")

STATE_FILE = "node_state_sol.json"
node_stats = {}

def load_state():
    global node_stats
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, 'r') as f: node_stats = json.load(f)
            print("📂 State Loaded.")
        except: pass

def save_state():
    try:
        with open(STATE_FILE, 'w') as f: json.dump(node_stats, f)
    except: pass

load_state()

# ======================================================
# 💸 SOLANA FUNCTIONS
# ======================================================

def send_sol(to_address_str, amount_sol, reason="Reward"):
    try:
        # เช็คก่อนว่ามีกระเป๋าไหม (กัน Error)
        if not to_address_str or len(to_address_str) < 10:
            print(f"⚠️ Skip Payment: No wallet for {reason}")
            return False

        to_pubkey = Pubkey.from_string(to_address_str)
        lamports = int(amount_sol * 1_000_000_000)
        
        transfer_ix = transfer(
            TransferParams(
                from_pubkey=sender_keypair.pubkey(),
                to_pubkey=to_pubkey,
                lamports=lamports
            )
        )
        
        txn = Transaction().add(transfer_ix)
        latest_blockhash = solana_client.get_latest_blockhash().value.blockhash
        txn.recent_blockhash = latest_blockhash
        
        txn.sign(sender_keypair)
        response = solana_client.send_raw_transaction(txn.serialize())
        
        sig = response.value
        print(f"💸 [PAID] {amount_sol} SOL -> {to_address_str[:4]}... ({reason})")
        return True
    except Exception as e:
        print(f"❌ Transfer Error ({reason}): {e}")
        return False

def send_sol_async(to_addr, amount, reason):
    task = threading.Thread(target=send_sol, args=(to_addr, amount, reason))
    task.start()

# ======================================================
# 🧠 CORE LOGIC
# ======================================================

def process_logic(device_id, raw_data):
    current_time = time.time()
    
    if device_id not in NODE_REGISTRY: return
    info = NODE_REGISTRY[device_id]
    
    if device_id not in node_stats:
        node_stats[device_id] = { 
            "last_seen": current_time, 
            "uptime_start": current_time,
            "data_count": 0
        }
    stats = node_stats[device_id]
    
    # --- 1. Data Count Reward (จ่ายเจ้าของ) ---
    stats["data_count"] = stats.get("data_count", 0) + 1
    
    if stats["data_count"] >= DATA_COUNT_TARGET:
        print(f"📦 {device_id} Data Target Reached!")
        # จ่ายเจ้าของ
        send_sol_async(info['owner_wallet'], DATA_COUNT_REWARD, "Data Bonus (Owner)")
        
        stats["data_count"] = 0
        save_state()
    else:
        print(f"📦 {device_id} Count: {stats['data_count']}/{DATA_COUNT_TARGET}")

    # --- 2. Uptime Reward (จ่ายทั้งคู่! Owner + Caretaker) ---
    gap = current_time - stats["last_seen"]
    
    if gap > ALLOWED_OFFLINE_SEC:
        print(f"💀 Node {device_id} Offline for {int(gap)}s -> Reset Streak.")
        stats["uptime_start"] = current_time
    else:
        uptime = current_time - stats["uptime_start"]
        if uptime >= UPTIME_TARGET_SEC:
            print(f"🏆 UPTIME JACKPOT! Paying Team...")
            
            # 🔥 จ่ายเจ้าของ (Owner)
            send_sol_async(info['owner_wallet'], UPTIME_REWARD_OWNER, "Uptime (Owner)")
            
            # 🔥 จ่ายคนดูแล (Caretaker) - เพิ่มตรงนี้ครับ
            # ใส่หน่วงเวลานิดนึง (0.5วิ) เพื่อไม่ให้ Transaction ชนกัน
            threading.Timer(0.5, send_sol_async, args=[info['caretaker_wallet'], UPTIME_REWARD_CARETAKER, "Uptime (Caretaker)"]).start()
            
            stats["uptime_start"] = current_time
            save_state()

    stats["last_seen"] = current_time
    
    if int(current_time) % 60 == 0: 
        save_state()

# ======================================================
# 👂 LISTENER
# ======================================================
def on_firebase_update(event):
    if event.event_type == 'put' and event.data:
        data = event.data
        if isinstance(data, dict) and 'device_id' in data:
            process_logic(data['device_id'], data.get('raw_data', ''))

print(f"👀 Watching Firebase...")
try:
    db.reference(FIREBASE_WATCH_PATH).listen(on_firebase_update)
except Exception as e: print(f"Listener Error: {e}")

while True: time.sleep(10)