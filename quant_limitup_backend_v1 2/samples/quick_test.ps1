
# Start the API first with run_windows.bat, then run:
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/market/sentiment
Invoke-RestMethod http://127.0.0.1:8000/api/v1/market/limitup-monitor
Invoke-RestMethod http://127.0.0.1:8000/api/v1/market/overview
