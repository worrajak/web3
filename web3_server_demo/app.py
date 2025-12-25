from flask import Flask, render_template, request, jsonify, session
from flask_socketio import SocketIO, emit, join_room, leave_room
import eventlet
import random
import time

# Use Eventlet for async mode
app = Flask(__name__)
app.secret_key = 'super_secret_key'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet')

# --- In-Memory Data Store ---
# Note: This data resets when the server restarts
user_balances = {}       # { address_str: float_balance }
iot_counters = {}        # { address_str: int_msg_count }
reward_pool = 1000.0     # Total RLD available for distribution

# Marketplace Config
MARKETPLACE_ITEMS = {
    'item_1': {'name': 'Water Cup', 'cost': 2.0, 'img': 'placeholder_cup.png'}, # Using placeholder text for now
    'item_2': {'name': 'Notebook', 'cost': 1.0, 'img': 'placeholder_notebook.png'}
}

# --- Routes ---
@app.route('/')
def home():
    return render_template('index.html')

# --- Socket.IO Events ---
@socketio.on('connect')
def handle_connect():
    print('Client connected')
    # Send initial Marketplace data
    emit('marketplace_config', MARKETPLACE_ITEMS)
    emit('reward_pool_update', {'pool': reward_pool}, broadcast=True)

@socketio.on('iot_data')
def handle_iot_data(data):
    """
    Receives IoT payload: { 'device_id': str, 'wallet_address': str, 'temp': float, 'humidity': float, 'dewpoint': float }
    """
    global reward_pool
    
    wallet = data.get('wallet_address')
    if not wallet:
        return

    # Update counters
    count = iot_counters.get(wallet, 0) + 1
    iot_counters[wallet] = count
    
    # Reward Logic: Every 100 messages = 0.1 RLD
    if count % 100 == 0:
        if reward_pool >= 0.1:
            current_bal = user_balances.get(wallet, 0.0)
            user_balances[wallet] = round(current_bal + 0.1, 2)
            reward_pool = round(reward_pool - 0.1, 2)
            print(f"*** REWARD GRANT *** Wallet {wallet} granted 0.1 RLD. Total: {user_balances[wallet]}")
            
            # Broadcast pool update
            emit('reward_pool_update', {'pool': reward_pool}, broadcast=True)

    # Broadcast update to dashboard (Room: 'dashboard')
    # For simplicity in this demo, just broadcast to everyone
    emit('dashboard_update', {
        'device_id': data.get('device_id'),
        'wallet': wallet,
        'temp': data.get('temp'),
        'humidity': data.get('humidity'),
        'dewpoint': data.get('dewpoint'),
        'count': count,
        'balance': user_balances.get(wallet, 0.0)
    }, broadcast=True)

@socketio.on('redeem_item')
def handle_redeem(data):
    """
    Payload: { 'item_id': str, 'wallet': str }
    """
    global reward_pool
    item_id = data.get('item_id')
    wallet = data.get('wallet')
    
    item = MARKETPLACE_ITEMS.get(item_id)
    if not item or not wallet:
        emit('redeem_response', {'success': False, 'message': 'Invalid Request'})
        return

    cost = item['cost']
    balance = user_balances.get(wallet, 0.0)

    if balance >= cost:
        user_balances[wallet] = round(balance - cost, 2)
        # Burn mechanism: tokens are removed from circulation (not added back to pool)
        
        emit('redeem_response', {
            'success': True, 
            'message': f"Redeemed {item['name']}!", 
            'new_balance': user_balances[wallet],
            'item_id': item_id
        })
        
        # Broadcast balance update so dashboard reflects it immediately for everyone observing this wallet
        emit('dashboard_update_balance', {
            'wallet': wallet, 
            'balance': user_balances[wallet]
        }, broadcast=True)
    else:
        emit('redeem_response', {'success': False, 'message': 'Insufficient Funds'})

if __name__ == '__main__':
    # Important: Use socketio.run instead of app.run
    socketio.run(app, debug=True, port=5000)
