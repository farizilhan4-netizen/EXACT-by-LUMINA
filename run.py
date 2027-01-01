from exact import create_app

app = create_app()

if __name__ == "__main__":
    # Localhost only: submitted code runs on this machine (see README).
    app.run(host="127.0.0.1", port=5000)
