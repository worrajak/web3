@echo off
echo ============================================
echo Starting Web3 Server Demo Environment
echo ============================================

echo [1/2] Starting Flask Server...
start "Web3 Flask Server" "C:\Users\worrajak\AppData\Local\Programs\Python\Python314\python.exe" app.py

echo Waiting for server to initialize...
timeout /t 5

echo [2/2] Starting IoT Simulator (2 Devices)...
start "IoT Simulator" "C:\Users\worrajak\AppData\Local\Programs\Python\Python314\python.exe" iot_simulation.py

echo.
echo ============================================
echo DONE!
echo Open your browser to: http://localhost:5000
echo ============================================
pause
