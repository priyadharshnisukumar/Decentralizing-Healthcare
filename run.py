from app import create_app

app = create_app()

if __name__ == "__main__":
    # debug=False by default: the Werkzeug debugger must never be exposed with medical data.
    app.run(debug=False)
