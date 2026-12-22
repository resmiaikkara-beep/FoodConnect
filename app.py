
from flask import Flask, render_template
from database.db import create_tables

app = Flask(__name__)

# Initialize database
create_tables()


@app.route("/")
def home():
    return render_template("index.html")


if __name__ == "__main__":
    app.run(debug=True)
