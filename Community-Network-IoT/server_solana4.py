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
from flask import Flask, jsonify, render_template_string
import logging

# ปิด Log ของ Flask ไม่ให้รกหน้าจอ Terminal
log = logging.getLogger('werkzeug')
log.setLevel(logging.ERROR)

# ======================================================
# ⚙️ 1. USER CONFIGURATION
# ======================================================

SOLANA_RPC = "https://api.devnet.solana.com"
SENDER_PRIVATE_KEY_BASE58 = "2PDUczwRfBDjJt2MrZm8pWqeYjgkBJc845nbMaVcJtJrHfTv3nmw8e8evwcwEVPwoYF54dabaYLz1fDeBcRqAjye"
FIREBASE_KEY_PATH = "firebase-key.json"
FIREBASE_DB_URL = "https://iot-blockchain-4d487-default-rtdb.firebaseio.com/"

# Firebase Paths
FIREBASE_DATA_PATH = "community_data"
FIREBASE_NODE_REGISTRY_PATH = "node_registry"
FIREBASE_GW_REGISTRY_PATH = "gateway_registry"

# --- กติกาการจ่ายเงิน ---
ALLOWED_OFFLINE_SEC = 150
DATA_COUNT_TARGET = 10        
DATA_COUNT_REWARD_NODE = 0.0001
DATA_COUNT_REWARD_GW = 0.00005
UPTIME_TARGET_SEC = 180       
UPTIME_REWARD_OWNER = 0.001
UPTIME_REWARD_CARETAKER = 0.001

# ======================================================
# 🚀 2. SYSTEM INIT & GLOBALS
# ======================================================
print("--- DePIN Server (Solana + Dashboard) Starting ---")

# Global State
node_stats = {}
NODE_REGISTRY = {}
GATEWAY_REGISTRY = {}
transaction_history = [] # เก็บประวัติการโอน
server_start_time = time.time()

# Connect Solana
try:
    solana_client = Client(SOLANA_RPC)
    sender_keypair = Keypair.from_base58_string(SENDER_PRIVATE_KEY_BASE58)
    my_address = str(sender_keypair.pubkey())
    bal = solana_client.get_balance(sender_keypair.pubkey()).value
    print(f"✅ Solana Ready! Bal: {bal/1e9:.4f} SOL")
except Exception as e:
    print(f"❌ Solana Error: {e}")
    exit()

# Connect Firebase
if not firebase_admin._apps:
    cred = credentials.Certificate(FIREBASE_KEY_PATH)
    firebase_admin.initialize_app(cred, {'databaseURL': FIREBASE_DB_URL})

STATE_FILE = "node_state_sol.json"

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
# 🌐 3. FLASK WEB DASHBOARD (ส่วนแสดงผล)
# ======================================================
app = Flask(__name__)

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Solana DePIN Command Center</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body { background-color: #0f172a; color: #e2e8f0; font-family: 'Segoe UI', monospace; }
        .card { background-color: #1e293b; border: 1px solid #334155; margin-bottom: 20px; box-shadow: 0 4px 6px rgba(0,0,0,0.3); }
        .card-header { background-color: #0f172a; border-bottom: 1px solid #334155; color: #38bdf8; font-weight: bold; text-transform: uppercase; letter-spacing: 1px;}
        .text-accent { color: #c084fc; } /* Solana Purple */
        .text-green { color: #4ade80; }
        .text-red { color: #f87171; }
        .status-dot { height: 10px; width: 10px; border-radius: 50%; display: inline-block; margin-right: 5px; }
        .online { background-color: #4ade80; box-shadow: 0 0 8px #4ade80; }
        .offline { background-color: #f87171; }
        table { color: #e2e8f0 !important; }
        th { color: #94a3b8 !important; font-weight: 600; }
        td { vertical-align: middle; }
        .sol-logo { color: #9945FF; font-weight: bold; }
    </style>
</head>
<body>
    <div class="container py-4">
        <div class="d-flex justify-content-between align-items-center mb-4">
            <h1><span class="sol-logo">◎</span> DePIN Dashboard</h1>
            <span class="badge bg-secondary" id="uptime">Server Uptime: 0s</span>
        </div>

        <div class="row">
            <div class="col-md-4">
                <div class="card p-3 text-center">
                    <h6 class="text-muted">SOLANA BALANCE</h6>
                    <h2 class="text-accent"><span id="sol-bal">--</span> SOL</h2>
                    <small id="wallet-addr" class="text-muted" style="font-size: 0.7em;">Loading...</small>
                </div>
            </div>
            <div class="col-md-4">
                <div class="card p-3 text-center">
                    <h6 class="text-muted">ACTIVE NODES</h6>
                    <h2 id="active-nodes">0</h2>
                </div>
            </div>
            <div class="col-md-4">
                <div class="card p-3 text-center">
                    <h6 class="text-muted">TOTAL PAYMENTS</h6>
                    <h2 id="total-tx" class="text-green">0</h2>
                </div>
            </div>
        </div>

        <div class="row">
            <div class="col-md-8">
                <div class="card">
                    <div class="card-header">📡 Node Registry & Status</div>
                    <div class="card-body p-0">
                        <table class="table table-dark table-hover mb-0">
                            <thead><tr><th style="padding-left:20px;">Status</th><th>ID</th><th>Progress (Count)</th><th>Last Seen</th></tr></thead>
                            <tbody id="node-table"></tbody>
                        </table>
                    </div>
                </div>
            </div>

            <div class="col-md-4">
                <div class="card">
                    <div class="card-header">🌐 Gateways</div>
                    <div class="card-body">
                        <ul class="list-group list-group-flush" id="gw-list"></ul>
                    </div>
                </div>
            </div>
        </div>

        <div class="card">
            <div class="card-header">💸 Recent Transactions (Last 20)</div>
            <div class="card-body p-0">
                <div style="max-height: 300px; overflow-y: auto;">
                    <table class="table table-dark table-sm mb-0">
                        <thead style="position: sticky; top: 0; background: #1e293b;">
                            <tr><th>Time</th><th>To</th><th>Amount</th><th>Reason</th><th>Sig</th></tr>
                        </thead>
                        <tbody id="tx-table"></tbody>
                    </table>
                </div>
            </div>
        </div>
    </div>

    <script>
        function updateDashboard() {
            fetch('/api/stats')
                .then(r => r.json())
                .then(data => {
                    document.getElementById('sol-bal').innerText = data.balance.toFixed(5);
                    document.getElementById('wallet-addr').innerText = data.address;
                    document.getElementById('active-nodes').innerText = data.active_count;
                    document.getElementById('total-tx').innerText = data.tx_history.length;
                    document.getElementById('uptime').innerText = 'Uptime: ' + data.uptime + 's';

                    // Update Nodes
                    const nodeBody = document.getElementById('node-table');
                    nodeBody.innerHTML = '';
                    if (data.nodes.length === 0) {
                        nodeBody.innerHTML = '<tr><td colspan="4" class="text-center text-muted p-3">No nodes registered</td></tr>';
                    }
                    data.nodes.forEach(n => {
                        const statusClass = n.online ? 'online' : 'offline';
                        const progressColor = n.count >= 8 ? 'text-green' : 'text-white';
                        const row = `<tr>
                            <td style="padding-left:20px;"><span class="status-dot ${statusClass}"></span></td>
                            <td><strong>${n.id}</strong> <br><small class="text-muted">${n.name}</small></td>
                            <td><span class="${progressColor}">📦 ${n.count}</span> / 10</td>
                            <td>${n.last_seen}s ago</td>
                        </tr>`;
                        nodeBody.innerHTML += row;
                    });

                    // Update Gateways
                    const gwList = document.getElementById('gw-list');
                    gwList.innerHTML = '';
                    if (data.gateways.length === 0) {
                        gwList.innerHTML = '<li class="list-group-item bg-transparent text-muted text-center">No gateways</li>';
                    }
                    data.gateways.forEach(g => {
                        gwList.innerHTML += `<li class="list-group-item bg-transparent text-white d-flex justify-content-between border-secondary">
                            <span>📡 ${g.id}</span>
                        </li>`;
                    });

                    // Update TX
                    const txBody = document.getElementById('tx-table');
                    txBody.innerHTML = '';
                    data.tx_history.forEach(tx => {
                        txBody.innerHTML += `<tr>
                            <td>${tx.time}</td>
                            <td>${tx.to}</td>
                            <td class="text-green">${tx.amount}</td>
                            <td>${tx.reason}</td>
                            <td><a href="https://explorer.solana.com/tx/${tx.sig}?cluster=devnet" target="_blank" class="text-accent">View</a></td>
                        </tr>`;
                    });
                });
        }
        setInterval(updateDashboard, 2000); // Refresh every 2s
        updateDashboard();
    </script>
</body>
</html>
"""

@app.route('/')
def home():
    return render_template_string(HTML_TEMPLATE)

@app.route('/api/stats')
def get_stats():
    # 1. Get Balance
    try:
        balance = solana_client.get_balance(sender_keypair.pubkey()).value / 1e9
    except:
        balance = 0.0

    current_time = time.time()
    
    # 2. Process Nodes
    nodes_data = []
    active_count = 0
    for nid, reg in NODE_REGISTRY.items():
        stats = node_stats.get(nid, {})
        last_seen = stats.get('last_seen', 0)
        gap = current_time - last_seen
        is_online = gap < ALLOWED_OFFLINE_SEC
        if is_online: active_count += 1
        
        # Safe name retrieval
        name = reg.get('name') if isinstance(reg, dict) else 'Unknown'
        
        nodes_data.append({
            "id": nid,
            "name": name,
            "count": stats.get('data_count', 0),
            "last_seen": int(gap) if last_seen > 0 else 9999,
            "online": is_online
        })
        
    # 3. Process Gateways
    gw_data = []
    for gid, reg in GATEWAY_REGISTRY.items():
        gw_data.append({"id": gid})

    return jsonify({
        "balance": balance,
        "address": str(sender_keypair.pubkey()),
        "active_count": active_count,
        "nodes": nodes_data,
        "gateways": gw_data,
        "tx_history": transaction_history,
        "uptime": int(current_time - server_start_time)
    })

def run_flask():
    app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)

# ======================================================
# 🔄 4. REGISTRY MANAGER
# ======================================================

def update_node_registry(event):
    global NODE_REGISTRY
    try:
        data = db.reference(FIREBASE_NODE_REGISTRY_PATH).get()
        NODE_REGISTRY = data if data else {}
        print(f"🔄 Node Registry Updated: {len(NODE_REGISTRY)} Nodes")
    except: pass

def update_gateway_registry(event):
    global GATEWAY_REGISTRY
    try:
        data = db.reference(FIREBASE_GW_REGISTRY_PATH).get()
        GATEWAY_REGISTRY = data if data else {}
        print(f"📡 Gateway Registry Updated: {len(GATEWAY_REGISTRY)} Gateways")
    except: pass

update_node_registry(None)
db.reference(FIREBASE_NODE_REGISTRY_PATH).listen(update_node_registry)
update_gateway_registry(None)
db.reference(FIREBASE_GW_REGISTRY_PATH).listen(update_gateway_registry)

# ======================================================
# 💸 5. SOLANA FUNCTIONS
# ======================================================

def send_sol(to_address_str, amount_sol, reason="Reward"):
    global transaction_history
    try:
        if not to_address_str or len(to_address_str) < 10: return False
        
        to_pubkey = Pubkey.from_string(to_address_str)
        lamports = int(amount_sol * 1_000_000_000)
        
        tx = Transaction().add(transfer(TransferParams(
            from_pubkey=sender_keypair.pubkey(), 
            to_pubkey=to_pubkey, 
            lamports=lamports
        )))
        
        tx.recent_blockhash = solana_client.get_latest_blockhash().value.blockhash
        tx.sign(sender_keypair)
        sig = solana_client.send_raw_transaction(tx.serialize()).value
        
        print(f"💸 [PAID] {amount_sol} SOL -> {to_address_str[:4]}... ({reason})")
        
        # 🔥 บันทึกประวัติลง Dashboard
        hist = {
            "time": time.strftime("%H:%M:%S"),
            "to": to_address_str[:6] + "...",
            "amount": amount_sol,
            "reason": reason,
            "sig": str(sig)
        }
        transaction_history.insert(0, hist)
        transaction_history = transaction_history[:20] # เก็บ 20 รายการล่าสุด
        
        return True
    except Exception as e:
        print(f"❌ Pay Error ({reason}): {e}")
        return False

def send_sol_async(to_addr, amount, reason):
    threading.Thread(target=send_sol, args=(to_addr, amount, reason)).start()

# ======================================================
# 🧠 6. CORE LOGIC
# ======================================================

def process_logic(device_id, raw_data_str, full_data):
    current_time = time.time()
    
    if device_id not in NODE_REGISTRY: return
    node_info = NODE_REGISTRY[device_id]
    
    # Init Stats
    if device_id not in node_stats:
        node_stats[device_id] = { "last_seen": current_time, "uptime_start": current_time, "data_count": 0 }
    stats = node_stats[device_id]
    
    # 🟡 Logic A: Count
    stats["data_count"] = stats.get("data_count", 0) + 1
    
    if stats["data_count"] >= DATA_COUNT_TARGET:
        print(f"📦 {device_id} Target Reached!")
        # 1. Pay Node
        send_sol_async(node_info.get('owner_wallet'), DATA_COUNT_REWARD_NODE, "Data Reward")
        # 2. Pay Gateway
        gateway_id = full_data.get('gateway_id')
        if gateway_id and gateway_id in GATEWAY_REGISTRY:
            gw_info = GATEWAY_REGISTRY[gateway_id]
            threading.Timer(0.5, send_sol_async, args=[gw_info.get('wallet'), DATA_COUNT_REWARD_GW, "Gateway Fee"]).start()
        
        stats["data_count"] = 0
        save_state()

    # 🟢 Logic B: Uptime
    gap = current_time - stats["last_seen"]
    if gap > ALLOWED_OFFLINE_SEC:
        stats["uptime_start"] = current_time
    else:
        if current_time - stats["uptime_start"] >= UPTIME_TARGET_SEC:
            print(f"🏆 {device_id} Uptime Jackpot!")
            send_sol_async(node_info.get('owner_wallet'), UPTIME_REWARD_OWNER, "Uptime Owner")
            caretaker_wallet = node_info.get('caretaker_wallet')
            if caretaker_wallet:
                threading.Timer(1.0, send_sol_async, args=[caretaker_wallet, UPTIME_REWARD_CARETAKER, "Uptime Caretaker"]).start()
            stats["uptime_start"] = current_time
            save_state()

    stats["last_seen"] = current_time
    if int(current_time) % 60 == 0: save_state()

# ======================================================
# 👂 7. MAIN EXECUTION
# ======================================================
def on_data_update(event):
    if event.event_type == 'put' and event.data:
        data = event.data
        if isinstance(data, dict) and 'device_id' in data:
            process_logic(data['device_id'], data.get('raw_data', ''), data)

if __name__ == "__main__":
    # 1. Start Web Dashboard (Background Thread)
    threading.Thread(target=run_flask, daemon=True).start()
    print("🌐 Dashboard running at: http://localhost:5000")
    
    # 2. Start Firebase Listener
    print(f"👀 Watching Sensors...")
    try:
        db.reference(FIREBASE_DATA_PATH).listen(on_data_update)
    except Exception as e: print(f"Listener Error: {e}")

    # 3. Keep Alive
    while True: time.sleep(10)