const btnConnect = document.getElementById('btn-connect');
const btnLogin = document.getElementById('btn-login');
const statusDiv = document.getElementById('status');
const walletInfo = document.getElementById('wallet-info');
const addressDisplay = document.getElementById('address-display');
const myBalanceDisplay = document.getElementById('my-balance');
const poolDisplay = document.getElementById('pool-display');
const dashboardSection = document.getElementById('dashboard-section');
const marketplaceSection = document.getElementById('marketplace-section');
const iotTableBody = document.getElementById('iot-table-body');

let provider;
let signer;
let userAddress;
let socket; // Socket.IO instance

// Initialize Socket.IO
function initSocket() {
    socket = io();

    socket.on('connect', () => {
        console.log('Connected to WebSocket Server');
    });

    socket.on('reward_pool_update', (data) => {
        poolDisplay.innerText = data.pool.toFixed(2);
    });

    socket.on('dashboard_update', (data) => {
        updateIoTTable(data);

        // If this update belongs to the current user, update their balance display
        if (data.wallet === userAddress) {
            myBalanceDisplay.innerText = data.balance.toFixed(2);
        }
    });

    socket.on('dashboard_update_balance', (data) => {
        // Generic balance update
        if (data.wallet === userAddress) {
            myBalanceDisplay.innerText = data.balance.toFixed(2);
        }
        // Also update table row if visible
        updateTableRowBalance(data.wallet, data.balance);
    });

    socket.on('redeem_response', (data) => {
        if (data.success) {
            alert(data.message);
            myBalanceDisplay.innerText = data.new_balance.toFixed(2);
        } else {
            alert("Redemption Failed: " + data.message);
        }
    });
}

function updateIoTTable(data) {
    // Check if row exists
    let row = document.getElementById(`row-${data.device_id}`);
    if (!row) {
        row = document.createElement('tr');
        row.id = `row-${data.device_id}`;
        // Columns: ID, Wallet, Temp, Hum, Dew, MsgCount, Balance
        row.innerHTML = `
            <td>${data.device_id}</td>
            <td style="font-size:0.8em; font-family:monospace;">${shortenAddress(data.wallet)}</td>
            <td class="temp">${data.temp}</td>
            <td class="hum">${data.humidity}</td>
            <td class="dew">${data.dewpoint}</td>
            <td class="count">${data.count}</td>
            <td class="bal" style="color:#10b981; font-weight:bold;">${data.balance.toFixed(2)}</td>
        `;
        iotTableBody.appendChild(row);
    } else {
        // Update content
        row.querySelector('.temp').innerText = data.temp;
        row.querySelector('.hum').innerText = data.humidity;
        row.querySelector('.dew').innerText = data.dewpoint;
        row.querySelector('.count').innerText = data.count;
        row.querySelector('.bal').innerText = data.balance.toFixed(2);
    }
}

function updateTableRowBalance(wallet, newBalance) {
    // Find any rows belonging to this wallet and update balance
    // Simple iteration for demo
    const rows = iotTableBody.querySelectorAll('tr');
    rows.forEach(row => {
        if (row.innerHTML.includes(shortenAddress(wallet))) {
            row.querySelector('.bal').innerText = newBalance.toFixed(2);
        }
    });
}

function shortenAddress(addr) {
    return addr.substring(0, 6) + '...' + addr.substring(addr.length - 4);
}

// Initialize Socket immediately to listen for events
initSocket();

// --- Wallet Connect Logic (Existing + Updated) ---
btnConnect.addEventListener('click', async () => {
    if (typeof ethers === 'undefined') {
        statusDiv.innerText = "Error: ethers.js not loaded.";
        statusDiv.className = "error";
        return;
    }

    statusDiv.innerText = "Detecting wallet...";

    // Quick polling for Metamask
    const waitForEthereum = () => new Promise(resolve => {
        if (window.ethereum) return resolve(window.ethereum);
        setTimeout(() => resolve(window.ethereum), 1000);
    });

    const ethProvider = await waitForEthereum();

    if (!ethProvider) {
        if (confirm("Metamask not found. Use Simulated Wallet?")) {
            connectSimulatedWallet();
        } else {
            statusDiv.innerText = "Metamask required.";
            statusDiv.className = "error";
        }
        return;
    }

    try {
        await ethProvider.request({ method: 'eth_requestAccounts' });
        provider = new ethers.providers.Web3Provider(ethProvider);
        signer = provider.getSigner();
        userAddress = await signer.getAddress();
        onWalletConnected(userAddress, "Metamask");
    } catch (e) {
        console.error(e);
        statusDiv.innerText = "Connect Error: " + e.message;
    }
});

function connectSimulatedWallet() {
    try {
        const randomWallet = ethers.Wallet.createRandom();
        // Mock provider
        provider = new ethers.providers.JsonRpcProvider("https://cloudflare-eth.com");
        signer = randomWallet.connect(provider);
        userAddress = randomWallet.address;
        onWalletConnected(userAddress, "Simulated Wallet");
    } catch (e) {
        statusDiv.innerText = "Sim Error: " + e.message;
    }
}

function onWalletConnected(address, type) {
    statusDiv.innerText = `Connected (${type})`;
    statusDiv.className = "success";
    addressDisplay.innerText = address;
    walletInfo.classList.remove('hidden');
    btnConnect.classList.add('hidden');

    // Show Dashboard & Marketplace immediately
    dashboardSection.classList.remove('hidden');
    marketplaceSection.classList.remove('hidden');

    // Note: We disabled the login flow requirement for viewing the dashboard 
    // to make the demo smoother, but kept the button if needed.
}

// --- Marketplace Logic ---
document.querySelectorAll('.btn-redeem').forEach(btn => {
    btn.addEventListener('click', () => {
        if (!userAddress) {
            alert("Please connect wallet first!");
            return;
        }
        const itemId = btn.getAttribute('data-id');
        socket.emit('redeem_item', { item_id: itemId, wallet: userAddress });
    });
});
