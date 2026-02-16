from flask import Flask, render_template, request, redirect, url_for
from pymongo import MongoClient
from bson.objectid import ObjectId

app = Flask(__name__)

# 1. MongoDB Connection
client = MongoClient("mongodb://localhost:27017/")
db = client["test"] 
users_collection = db["users"]

# 2. Home Route (Displays the table)
@app.route("/")
def index():
    all_data = list(users_collection.find())
    return render_template('index.html', users=all_data)

# 3. Add User Route
@app.route('/add', methods=['POST'])
def add_user():
    name = request.form.get('name')
    email = request.form.get('email')
    status = request.form.get('status')

    if name and email:
        users_collection.insert_one({
            "name": name, 
            "email": email, 
            "status": status
        })
    return redirect(url_for('index'))

# 4. Delete User Route
@app.route('/delete/<user_id>')
def delete_user(user_id):
    users_collection.delete_one({"_id": ObjectId(user_id)})
    return redirect(url_for('index'))

# 5. Run the Server (Must be at the very bottom)
if __name__ == "__main__":
    app.run(debug=True)