from app import app
from scheduler import start_worker

if __name__ == "__main__":
    start_worker()
    app.run(host="0.0.0.0", port=5000)
