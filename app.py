from flask import Flask, render_template, request, redirect, url_for, flash
from pymongo import MongoClient
from bson.objectid import ObjectId

app = Flask(__name__)
app.secret_key = "dev-secret"  # for flash messages

# --- MongoDB setup (simple local connection) ---
client = MongoClient("mongodb+srv://Shrinithi:imrangopika@cluster0.k5c8iqr.mongodb.net/")
db = client["pet_adoption"]
pets_col = db["pets"]
apps_col = db["applications"]

# ---------- Helpers ----------
def get_pet(pet_id):
    pet = pets_col.find_one({"_id": ObjectId(pet_id)})
    return pet

def count_pending_apps_for_pet(pet_id):
    return apps_col.count_documents({"pet_id": ObjectId(pet_id), "status": "pending"})

def screening_score(form):
    """Super simple score: good answers give points."""
    score = 0
    # must agree to care
    if form.get("agree_care") == "yes":
        score += 2
    else:
        score -= 5

    home_type = form.get("home_type")
    if home_type == "own":
        score += 1
    elif home_type == "rent":
        if form.get("landlord_ok") == "yes":
            score += 1
        else:
            score -= 2

    if form.get("has_yard") == "yes":
        score += 1

    # time at home per day
    try:
        hours = int(form.get("hours_at_home", "0"))
        if hours >= 4:
            score += 1
    except ValueError:
        pass

    if form.get("other_pets") == "yes":
        if form.get("pets_vaccinated") == "yes":
            score += 1
        else:
            score -= 1

    return score

# ---------- Routes ----------
@app.route("/")
def home():
    # Show all pets (newest first)
    pets = list(pets_col.find().sort("_id", -1))
    return render_template("index.html", pets=pets)

@app.route("/pets/new", methods=["GET", "POST"])
def add_pet():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        animal_type = request.form.get("animal_type", "").strip()
        age = request.form.get("age", "").strip()
        description = request.form.get("description", "").strip()

        if not name or not animal_type or not age:
            flash("Please fill in name, type and age.", "error")
            return redirect(url_for("add_pet"))

        pet_doc = {
            "name": name,
            "animal_type": animal_type,
            "age": age,
            "description": description,
            "status": "Available"  # Available | Pending | Adopted
        }
        pets_col.insert_one(pet_doc)
        flash("Pet added!", "success")
        return redirect(url_for("home"))

    return render_template("add_pet.html")

@app.route("/pets/<pet_id>")
def pet_detail(pet_id):
    pet = get_pet(pet_id)
    if not pet:
        flash("Pet not found.", "error")
        return redirect(url_for("home"))

    pet_apps = list(apps_col.find({"pet_id": ObjectId(pet_id)}).sort("_id", -1))
    return render_template("pet_detail.html", pet=pet, applications=pet_apps)

@app.route("/apply/<pet_id>", methods=["GET", "POST"])
def apply(pet_id):
    pet = get_pet(pet_id)
    if not pet:
        flash("Pet not found.", "error")
        return redirect(url_for("home"))

    if request.method == "POST":
        # Applicant info
        applicant = {
            "full_name": request.form.get("full_name", "").strip(),
            "email": request.form.get("email", "").strip(),
            "phone": request.form.get("phone", "").strip(),
        }

        # Screening answers
        form = request.form
        score = screening_score(form)
        recommended = score >= 2  # simple threshold

        app_doc = {
            "pet_id": ObjectId(pet_id),
            "pet_name": pet["name"],
            "applicant": applicant,
            "answers": {
                "home_type": form.get("home_type"),
                "landlord_ok": form.get("landlord_ok"),
                "has_yard": form.get("has_yard"),
                "hours_at_home": form.get("hours_at_home"),
                "other_pets": form.get("other_pets"),
                "pets_vaccinated": form.get("pets_vaccinated"),
                "agree_care": form.get("agree_care"),
            },
            "score": score,
            "recommended": recommended,
            "status": "pending"  # pending | approved | rejected
        }
        apps_col.insert_one(app_doc)

        # When someone applies, mark pet as Pending
        pets_col.update_one({"_id": ObjectId(pet_id)}, {"$set": {"status": "Pending"}})

        flash("Application submitted! Shelter will review it soon.", "success")
        return redirect(url_for("pet_detail", pet_id=pet_id))

    return render_template("apply.html", pet=pet)

@app.route("/applications")
def applications():
    # List all applications for review
    all_apps = list(apps_col.find().sort("_id", -1))
    return render_template("applications.html", apps=all_apps)

@app.route("/applications/<app_id>/status", methods=["POST"])
def update_application_status(app_id):
    new_status = request.form.get("status")  # approved or rejected
    app_doc = apps_col.find_one({"_id": ObjectId(app_id)})
    if not app_doc:
        flash("Application not found.", "error")
        return redirect(url_for("applications"))

    if new_status not in ("approved", "rejected"):
        flash("Invalid status.", "error")
        return redirect(url_for("applications"))

    apps_col.update_one({"_id": ObjectId(app_id)}, {"$set": {"status": new_status}})
    pet_id = str(app_doc["pet_id"])

    if new_status == "approved":
        # Mark pet as Adopted
        pets_col.update_one({"_id": ObjectId(pet_id)}, {"$set": {"status": "Adopted"}})
        flash("Application approved. Pet marked as Adopted.", "success")
    else:
        # If no other pending applications exist, make pet Available again
        if count_pending_apps_for_pet(pet_id) == 0:
            pets_col.update_one({"_id": ObjectId(pet_id)}, {"$set": {"status": "Available"}})
        flash("Application rejected.", "info")

    return redirect(url_for("applications"))

if __name__ == "__main__":
    app.run(debug=True)
