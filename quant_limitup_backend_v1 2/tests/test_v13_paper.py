from fastapi.testclient import TestClient
from app.main import app, risk_config


def test_v13_paper_workflow():
    client = TestClient(app)
    # Relax the per-order test cap so the high-priced demo lot can exercise fill/T+1.
    risk_config.max_single_order_pct = 25.0
    assert client.get('/health').json()['version'] == '1.3.0'
    account = client.get('/api/v1/account').json()
    assert account['cash'] == 100000.0
    assert account['live_trading_enabled'] is False

    # This demo quote has an executable ask at 192.60 and visible size.
    risk_config.max_single_order_pct = 10.0
    capped = client.post('/api/v1/orders', json={
        'symbol': '300750.SZ', 'side': 'buy', 'quantity': 100,
        'price': 192.60, 'mode': 'paper'
    })
    assert capped.status_code == 422 and '单笔委托' in capped.text
    risk_config.max_single_order_pct = 25.0  # allow this single demo lot to exercise matching
    order = client.post('/api/v1/orders', json={
        'symbol': '300750.SZ', 'side': 'buy', 'quantity': 100,
        'price': 192.60, 'mode': 'paper'
    })
    assert order.status_code == 200, order.text
    assert order.json()['status'] == 'pending'

    match = client.post('/api/v1/paper/match')
    assert match.status_code == 200
    assert len(match.json()['new_fills']) == 1

    account = client.get('/api/v1/account').json()
    assert account['cash'] < 100000
    assert account['position_count'] == 1
    assert account['positions'][0]['frozen_quantity'] == 100  # T+1

    sell = client.post('/api/v1/orders', json={
        'symbol': '300750.SZ', 'side': 'sell', 'quantity': 100,
        'price': 192.59, 'mode': 'paper'
    })
    assert sell.status_code == 422
    assert 'T+1' in sell.text

    bad_lot = client.post('/api/v1/orders', json={
        'symbol': '300750.SZ', 'side': 'buy', 'quantity': 150,
        'price': 192.60, 'mode': 'paper'
    })
    assert bad_lot.status_code == 422

    live = client.post('/api/v1/orders', json={
        'symbol': '300750.SZ', 'side': 'buy', 'quantity': 100,
        'price': 192.60, 'mode': 'live'
    })
    assert live.status_code == 403

    review = client.get('/api/v1/paper/review')
    assert review.status_code == 200
    assert review.json()['fill_count'] == 1
    assert client.get('/api/v1/auction/status').json()['available'] is False


def test_cancel_unfilled_paper_order():
    client = TestClient(app)
    risk_config.max_single_order_pct = 25.0
    order = client.post('/api/v1/orders', json={
        'symbol': '600000.SH', 'side': 'buy', 'quantity': 100,
        'price': 10.82, 'mode': 'paper'
    })
    assert order.status_code == 200, order.text
    order_id = order.json()['id']
    cancelled = client.delete(f'/api/v1/orders/{order_id}')
    assert cancelled.status_code == 200
    assert cancelled.json()['status'] == 'cancelled'
