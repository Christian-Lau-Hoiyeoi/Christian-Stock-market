import json
import random
import time
import threading
import datetime
from flask import Flask, render_template_string, request, redirect, url_for, session, jsonify
import pandas as pd
import numpy as np

app = Flask(__name__)
app.secret_key = 'simulate_stock_key_2026'  # 请在实际部署时修改

# ---------- 模拟股票数据 ----------
STOCKS = {
    '600519': {'name': '贵州茅台', 'price': 1680.00, 'history': []},
    '300750': {'name': '宁德时代', 'price': 210.50, 'history': []},
    '601318': {'name': '中国平安', 'price': 45.30, 'history': []},
    '002594': {'name': '比亚迪', 'price': 260.80, 'history': []},
    '688981': {'name': '中芯国际', 'price': 52.60, 'history': []},
}
# 初始化历史价格 (保存最近20个)
for code in STOCKS:
    STOCKS[code]['history'] = [STOCKS[code]['price']] * 20

# 用户数据结构: {username: {"password": str, "balance": float, "holdings": {code: shares}, "transactions": []}}
users = {}

# 交易时段判断函数
def is_trading_time():
    now = datetime.datetime.now()
    weekday = now.weekday()  # 0-4 周一至周五
    if weekday >= 5:
        return False
    current_time = now.time()
    morning_start = datetime.time(9, 30)
    morning_end = datetime.time(11, 30)
    afternoon_start = datetime.time(13, 0)
    afternoon_end = datetime.time(15, 0)
    if (morning_start <= current_time <= morning_end) or (afternoon_start <= current_time <= afternoon_end):
        return True
    return False

# 价格更新引擎 (后台线程)
def update_prices():
    while True:
        if is_trading_time():
            for code, info in STOCKS.items():
                old_price = info['price']
                # 随机游走： ±0.8% 波动，同时加入随机趋势
                change_pct = np.random.normal(0, 0.005)  # 均值为0，标准差0.5%
                # 限制每日最大涨跌幅 ±5% (模拟真实市场)
                change_pct = max(min(change_pct, 0.05), -0.05)
                new_price = old_price * (1 + change_pct)
                # 确保价格为正
                new_price = round(max(new_price, 0.01), 2)
                info['price'] = new_price
                # 更新历史价格 (保留最近20个)
                info['history'].append(new_price)
                if len(info['history']) > 20:
                    info['history'].pop(0)
        # 非交易时段价格不变
        time.sleep(3)  # 每3秒更新一次，模拟实时行情

# 启动价格更新线程 (守护线程)
price_thread = threading.Thread(target=update_prices, daemon=True)
price_thread.start()

# ---------- 辅助函数 ----------
def get_user_data(username):
    if username not in users:
        return None
    user = users[username]
    # 计算总资产
    total_value = user['balance']
    for code, shares in user['holdings'].items():
        if code in STOCKS:
            total_value += shares * STOCKS[code]['price']
    return {
        'balance': round(user['balance'], 2),
        'holdings': user['holdings'],
        'transactions': user['transactions'],
        'total_value': round(total_value, 2)
    }

# ---------- 路由 ----------
@app.route('/')
def index():
    if 'username' not in session:
        return redirect(url_for('login'))
    return render_template_string(MAIN_HTML, username=session['username'])

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        if username in users and users[username]['password'] == password:
            session['username'] = username
            return redirect(url_for('index'))
        else:
            return render_template_string(LOGIN_HTML, error='用户名或密码错误')
    return render_template_string(LOGIN_HTML, error=None)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        if username in users:
            return render_template_string(REGISTER_HTML, error='用户名已存在')
        # 创建新用户，初始资金10万，空持仓
        users[username] = {
            'password': password,
            'balance': 100000.00,
            'holdings': {},
            'transactions': []
        }
        session['username'] = username
        return redirect(url_for('index'))
    return render_template_string(REGISTER_HTML, error=None)

@app.route('/logout')
def logout():
    session.pop('username', None)
    return redirect(url_for('login'))

@app.route('/api/quote')
def api_quote():
    """获取实时行情 (所有股票)"""
    quotes = {}
    for code, info in STOCKS.items():
        quotes[code] = {
            'name': info['name'],
            'price': info['price'],
            'change_pct': 0  # 计算相对前一个历史价格的涨跌幅
        }
        if len(info['history']) >= 2:
            prev = info['history'][-2]
            if prev != 0:
                quotes[code]['change_pct'] = round((info['price'] - prev) / prev * 100, 2)
    return jsonify(quotes)

@app.route('/api/kline/<code>')
def api_kline(code):
    """返回某只股票的历史价格 (最近20个)"""
    if code not in STOCKS:
        return jsonify({'error': 'invalid code'}), 400
    return jsonify({'history': STOCKS[code]['history']})

@app.route('/api/account')
def api_account():
    if 'username' not in session:
        return jsonify({'error': 'not logged in'}), 401
    user = users[session['username']]
    holdings = []
    for code, shares in user['holdings'].items():
        if code in STOCKS:
            price = STOCKS[code]['price']
            value = shares * price
            holdings.append({
                'code': code,
                'name': STOCKS[code]['name'],
                'shares': shares,
                'price': price,
                'value': round(value, 2)
            })
    return jsonify({
        'balance': round(user['balance'], 2),
        'holdings': holdings,
        'total_asset': round(user['balance'] + sum(h['value'] for h in holdings), 2)
    })

@app.route('/api/trade', methods=['POST'])
def api_trade():
    if 'username' not in session:
        return jsonify({'error': 'not logged in'}), 401
    data = request.get_json()
    action = data.get('action')  # 'buy' or 'sell'
    code = data.get('code')
    shares = int(data.get('shares', 0))
    if code not in STOCKS:
        return jsonify({'error': 'invalid stock code'}), 400
    if shares <= 0:
        return jsonify({'error': 'shares must be positive'}), 400

    user = users[session['username']]
    price = STOCKS[code]['price']
    amount = price * shares
    now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    if action == 'buy':
        if user['balance'] < amount:
            return jsonify({'error': '余额不足'}), 400
        user['balance'] -= amount
        user['holdings'][code] = user['holdings'].get(code, 0) + shares
        # 记录交易
        user['transactions'].append({
            'time': now,
            'action': '买入',
            'code': code,
            'name': STOCKS[code]['name'],
            'shares': shares,
            'price': price,
            'amount': round(amount, 2)
        })
        return jsonify({'success': True, 'message': f'成功买入 {shares} 股 {STOCKS[code]["name"]}'})
    elif action == 'sell':
        if user['holdings'].get(code, 0) < shares:
            return jsonify({'error': '持股不足'}), 400
        user['balance'] += amount
        user['holdings'][code] -= shares
        if user['holdings'][code] == 0:
            del user['holdings'][code]
        user['transactions'].append({
            'time': now,
            'action': '卖出',
            'code': code,
            'name': STOCKS[code]['name'],
            'shares': shares,
            'price': price,
            'amount': round(amount, 2)
        })
        return jsonify({'success': True, 'message': f'成功卖出 {shares} 股 {STOCKS[code]["name"]}'})
    else:
        return jsonify({'error': 'invalid action'}), 400

@app.route('/api/transactions')
def api_transactions():
    if 'username' not in session:
        return jsonify({'error': 'not logged in'}), 401
    user = users[session['username']]
    # 返回最近50条交易记录
    return jsonify(user['transactions'][-50:])

# ---------- HTML 模板 ----------
LOGIN_HTML = '''
<!DOCTYPE html>
<html>
<head>
    <title>模拟股票交易 - 登录</title>
    <style>
        body { font-family: Arial; background: #f0f2f5; display: flex; justify-content: center; align-items: center; height: 100vh; }
        .card { background: white; padding: 30px; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); width: 300px; }
        input { width: 100%; padding: 8px; margin: 8px 0; box-sizing: border-box; }
        button { width: 100%; padding: 10px; background: #1890ff; color: white; border: none; border-radius: 4px; cursor: pointer; }
        .error { color: red; }
    </style>
</head>
<body>
    <div class="card">
        <h2>登录模拟交易系统</h2>
        {% if error %}<p class="error">{{ error }}</p>{% endif %}
        <form method="post">
            <input type="text" name="username" placeholder="用户名" required>
            <input type="password" name="password" placeholder="密码" required>
            <button type="submit">登录</button>
        </form>
        <p style="margin-top:10px">没有账号？ <a href="/register">立即注册</a></p>
    </div>
</body>
</html>
'''

REGISTER_HTML = '''
<!DOCTYPE html>
<html>
<head>
    <title>模拟股票交易 - 注册</title>
    <style>/* 同上 */ body { font-family: Arial; background: #f0f2f5; display: flex; justify-content: center; align-items: center; height: 100vh; }
    .card { background: white; padding: 30px; border-radius: 10px; width: 300px; } input { width: 100%; padding: 8px; margin: 8px 0; } button { width: 100%; padding: 10px; background: #1890ff; color: white; border: none; } .error { color:red; }
    </style>
</head>
<body>
    <div class="card">
        <h2>注册新用户</h2>
        {% if error %}<p class="error">{{ error }}</p>{% endif %}
        <form method="post">
            <input type="text" name="username" placeholder="用户名" required>
            <input type="password" name="password" placeholder="密码" required>
            <button type="submit">注册</button>
        </form>
        <p>已有账号？ <a href="/login">去登录</a></p>
    </div>
</body>
</html>
'''

MAIN_HTML = '''
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>模拟股票交易系统</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
    <style>
        body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; margin: 20px; background: #eef2f5; }
        .container { max-width: 1400px; margin: auto; }
        .header { background: white; padding: 15px; border-radius: 8px; margin-bottom: 20px; display: flex; justify-content: space-between; align-items: center; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
        .account-info { font-weight: bold; }
        .logout-btn { background: #ff4d4f; color: white; padding: 6px 12px; border: none; border-radius: 4px; cursor: pointer; text-decoration: none; }
        .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
        .card { background: white; border-radius: 10px; padding: 15px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); margin-bottom: 20px; }
        .stock-table { width: 100%; border-collapse: collapse; }
        .stock-table th, .stock-table td { padding: 8px; text-align: left; border-bottom: 1px solid #ddd; }
        .buy-btn, .sell-btn { padding: 4px 8px; margin: 0 2px; cursor: pointer; border: none; border-radius: 3px; }
        .buy-btn { background: #52c41a; color: white; }
        .sell-btn { background: #faad14; color: white; }
        .trade-form { margin-top: 10px; display: flex; gap: 10px; align-items: center; }
        .trade-form input { width: 80px; padding: 4px; }
        .kline-box { margin-top: 20px; }
        canvas { max-height: 300px; width: 100%; }
        .holdings-table { width: 100%; border-collapse: collapse; margin-top: 10px; }
        .transactions { max-height: 300px; overflow-y: auto; font-size: 12px; }
        .refresh-note { font-size: 12px; color: gray; margin-top: 5px; }
        button { cursor: pointer; }
        .selected { background: #e6f7ff; }
    </style>
</head>
<body>
<div class="container">
    <div class="header">
        <h2>📈 模拟股票交易系统</h2>
        <div>
            <span class="account-info">用户: {{ username }} | 总资产: <span id="totalAsset">加载中...</span></span>
            <a href="/logout" class="logout-btn" style="margin-left: 20px;">退出</a>
        </div>
    </div>

    <div class="grid">
        <!-- 左侧：行情与交易 -->
        <div>
            <div class="card">
                <h3>实时行情 (3秒自动刷新)</h3>
                <table class="stock-table" id="quoteTable">
                    <thead><tr><th>代码</th><th>名称</th><th>现价</th><th>涨跌幅</th><th>操作</th></tr></thead>
                    <tbody></tbody>
                </table>
                <div class="refresh-note">⏱️ 交易时段: 周一至周五 9:30-11:30 / 13:00-15:00 (实时波动)</div>
            </div>
            <div class="card">
                <h3>📊 K线图 (最近20个价格点)</h3>
                <div class="kline-box">
                    <select id="stockSelector" onchange="changeStock()"></select>
                    <canvas id="klineChart" width="400" height="200"></canvas>
                </div>
            </div>
        </div>

        <!-- 右侧：账户与交易 -->
        <div>
            <div class="card">
                <h3>💰 我的持仓</h3>
                <table class="holdings-table" id="holdingsTable">
                    <thead><tr><th>代码</th><th>名称</th><th>持股数</th><th>现价</th><th>市值</th></tr></thead>
                    <tbody><tr><td colspan="5">暂无持仓</td></tr></tbody>
                </table>
                <div style="margin-top: 10px;">现金余额: <span id="balance">0.00</span> 元</div>
            </div>
            <div class="card">
                <h3>✍️ 下单交易</h3>
                <div>
                    股票代码: <select id="tradeCode"></select><br>
                    操作: 
                    <label><input type="radio" name="action" value="buy" checked> 买入</label>
                    <label><input type="radio" name="action" value="sell"> 卖出</label><br>
                    数量(股): <input type="number" id="shares" min="1" value="100"><br>
                    <button onclick="submitTrade()">确认下单</button>
                    <span id="tradeMsg" style="margin-left: 10px;"></span>
                </div>
            </div>
            <div class="card">
                <h3>📜 交易记录 (最近50条)</h3>
                <div id="transactions" class="transactions">暂无记录</div>
            </div>
        </div>
    </div>
</div>

<script>
    let currentKlineCode = '600519';
    let klineChart = null;

    // 获取行情并刷新表格
    function refreshQuotes() {
        fetch('/api/quote')
            .then(res => res.json())
            .then(data => {
                const tbody = document.querySelector('#quoteTable tbody');
                tbody.innerHTML = '';
                for (const [code, info] of Object.entries(data)) {
                    const row = tbody.insertRow();
                    row.insertCell(0).innerText = code;
                    row.insertCell(1).innerText = info.name;
                    row.insertCell(2).innerText = info.price.toFixed(2);
                    const changeCell = row.insertCell(3);
                    const change = info.change_pct;
                    changeCell.innerText = (change > 0 ? '+' : '') + change + '%';
                    changeCell.style.color = change >= 0 ? 'red' : 'green';
                    const actionCell = row.insertCell(4);
                    const buyBtn = document.createElement('button');
                    buyBtn.innerText = '买入';
                    buyBtn.className = 'buy-btn';
                    buyBtn.onclick = () => fillTradeForm(code, 'buy');
                    const sellBtn = document.createElement('button');
                    sellBtn.innerText = '卖出';
                    sellBtn.className = 'sell-btn';
                    sellBtn.onclick = () => fillTradeForm(code, 'sell');
                    actionCell.appendChild(buyBtn);
                    actionCell.appendChild(sellBtn);
                }
                refreshAccount();  // 同时更新账户数据
                refreshTransactions();
            });
    }

    function fillTradeForm(code, action) {
        document.getElementById('tradeCode').value = code;
        document.querySelector(`input[name="action"][value="${action}"]`).checked = true;
    }

    function refreshAccount() {
        fetch('/api/account')
            .then(res => res.json())
            .then(data => {
                document.getElementById('balance').innerText = data.balance.toFixed(2);
                let total = data.total_asset;
                document.getElementById('totalAsset').innerText = total.toFixed(2);
                const holdingsBody = document.querySelector('#holdingsTable tbody');
                holdingsBody.innerHTML = '';
                if (data.holdings.length === 0) {
                    holdingsBody.innerHTML = '<tr><td colspan="5">暂无持仓</td></tr>';
                } else {
                    data.holdings.forEach(h => {
                        const row = holdingsBody.insertRow();
                        row.insertCell(0).innerText = h.code;
                        row.insertCell(1).innerText = h.name;
                        row.insertCell(2).innerText = h.shares;
                        row.insertCell(3).innerText = h.price.toFixed(2);
                        row.insertCell(4).innerText = h.value.toFixed(2);
                    });
                }
            });
    }

    function refreshTransactions() {
        fetch('/api/transactions')
            .then(res => res.json())
            .then(data => {
                const div = document.getElementById('transactions');
                if (data.length === 0) {
                    div.innerHTML = '暂无交易记录';
                    return;
                }
                let html = '<table style="width:100%;font-size:12px;"><tr><th>时间</th><th>操作</th><th>股票</th><th>数量</th><th>价格</th><th>金额</th></tr>';
                data.forEach(t => {
                    html += `<tr>
                        <td>${t.time}</td>
                        <td style="color:${t.action === '买入' ? 'red' : 'green'}">${t.action}</td>
                        <td>${t.name}(${t.code})</td>
                        <td>${t.shares}</td>
                        <td>${t.price.toFixed(2)}</td>
                        <td>${t.amount.toFixed(2)}</td>
                    </tr>`;
                });
                html += '</table>';
                div.innerHTML = html;
            });
    }

    function submitTrade() {
        const code = document.getElementById('tradeCode').value;
        const action = document.querySelector('input[name="action"]:checked').value;
        const shares = parseInt(document.getElementById('shares').value);
        if (isNaN(shares) || shares <= 0) {
            alert('请输入正确的数量');
            return;
        }
        fetch('/api/trade', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({code: code, action: action, shares: shares})
        })
        .then(res => res.json())
        .then(data => {
            if (data.error) {
                document.getElementById('tradeMsg').innerText = '❌ ' + data.error;
            } else {
                document.getElementById('tradeMsg').innerText = '✅ ' + data.message;
                setTimeout(() => { document.getElementById('tradeMsg').innerText = ''; }, 3000);
                refreshQuotes();  // 刷新所有数据
            }
        })
        .catch(err => {
            document.getElementById('tradeMsg').innerText = '网络错误';
        });
    }

    function changeStock() {
        const select = document.getElementById('stockSelector');
        currentKlineCode = select.value;
        loadKline(currentKlineCode);
    }

    function loadKline(code) {
        fetch(`/api/kline/${code}`)
            .then(res => res.json())
            .then(data => {
                const prices = data.history;
                if (klineChart) {
                    klineChart.data.datasets[0].data = prices;
                    klineChart.update();
                } else {
                    const ctx = document.getElementById('klineChart').getContext('2d');
                    klineChart = new Chart(ctx, {
                        type: 'line',
                        data: {
                            labels: prices.map((_, i) => i+1),
                            datasets: [{
                                label: '收盘价 (元)',
                                data: prices,
                                borderColor: 'rgb(75, 192, 192)',
                                tension: 0.1,
                                fill: false
                            }]
                        },
                        options: { responsive: true, maintainAspectRatio: true }
                    });
                }
            });
    }

    function initStockSelector() {
        fetch('/api/quote')
            .then(res => res.json())
            .then(data => {
                const select = document.getElementById('stockSelector');
                select.innerHTML = '';
                for (const code of Object.keys(data)) {
                    const opt = document.createElement('option');
                    opt.value = code;
                    opt.innerText = `${code} ${data[code].name}`;
                    select.appendChild(opt);
                }
                loadKline(currentKlineCode);
            });
    }

    // 初始化下拉交易代码
    function initTradeCodeSelect() {
        fetch('/api/quote')
            .then(res => res.json())
            .then(data => {
                const select = document.getElementById('tradeCode');
                select.innerHTML = '';
                for (const code of Object.keys(data)) {
                    const opt = document.createElement('option');
                    opt.value = code;
                    opt.innerText = `${code} ${data[code].name}`;
                    select.appendChild(opt);
                }
            });
    }

    // 自动刷新
    setInterval(() => {
        refreshQuotes();
    }, 3000);
    // 启动
    refreshQuotes();
    initStockSelector();
    initTradeCodeSelect();
</script>
</body>
</html>
'''

if __name__ == '__main__':
    print("="*50)
    print("模拟股票交易系统启动")
    print("访问地址: http://127.0.0.1:5000")
    print("交易时段(模拟): 周一至周五 9:30-11:30, 13:00-15:00")
    print("价格每3秒波动一次")
    print("="*50)
    app.run(debug=True, host='0.0.0.0', port=5000)