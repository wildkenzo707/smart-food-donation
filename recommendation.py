"""
recommendation.py
-----------------
Explainable NGO recommendation system for the Smart Food Waste Reduction
& Food Donation Platform.

ARCHITECTURE NOTE (Honest Prototype Design):
1. Primary engine: A transparent, weighted rule-based scorer evaluating:
   - Location / service-area match (and Haversine distance when coordinates exist)
   - Module compatibility (food_waste vs calamity_relief vs both)
   - Donation category match
   - Quantity vs NGO capacity fit
2. Scikit-learn integration: Uses TfidfVectorizer + cosine_similarity from
   scikit-learn (when installed) to compute text similarity between the donation
   description/location and each NGO's accepted categories and service area.
   This demonstrates a clean, beginner-friendly NLP similarity signal that can
   later be expanded into a trained ML ranking model once real outcome data
   is collected.

We explicitly label the engine as a hybrid rule-based + text-similarity
prototype rather than claiming it is a trained production AI model.
"""

import math

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False


def haversine_km(lat1, lon1, lat2, lon2):
    """Calculate approximate straight-line distance in km between two GPS points."""
    if None in (lat1, lon1, lat2, lon2):
        return None
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return r * (2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))


def _compute_text_similarity(donation_text, ngo_texts):
    """
    Compute TF-IDF cosine similarity scores between one donation query and
    a list of NGO profile descriptions using scikit-learn.
    Returns a list of floats in [0.0, 1.0].
    """
    if not SKLEARN_AVAILABLE or not ngo_texts:
        return [0.0] * len(ngo_texts)

    corpus = [donation_text] + ngo_texts
    try:
        vectorizer = TfidfVectorizer(stop_words="english")
        tfidf_matrix = vectorizer.fit_transform(corpus)
        sims = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:]).flatten()
        return [float(s) for s in sims]
    except Exception:
        return [0.0] * len(ngo_texts)


def recommend_ngos(donation, ngos, top_k=4):
    """
    Rank NGOs for a given donation dictionary and return top_k recommendations
    along with a clear score breakdown and human-readable reasons.

    Expected keys in `donation`:
      - module_type ('food_waste' or 'calamity_relief')
      - category_name (str)
      - quantity (float)
      - city (str)
      - pickup_location (str)
      - description (optional str)
      - latitude / longitude (optional float)
    """
    if not ngos:
        return []

    module_type = (donation.get("module_type") or "food_waste").strip()
    category_name = (donation.get("category_name") or "").strip()
    city = (donation.get("city") or "").strip().lower()
    pickup_loc = (donation.get("pickup_location") or "").strip().lower()
    try:
        quantity = float(donation.get("quantity") or 0)
    except (TypeError, ValueError):
        quantity = 0.0

    d_lat = donation.get("latitude")
    d_lng = donation.get("longitude")

    # Prepare text similarity using scikit-learn TF-IDF
    donation_text = " ".join([
        module_type.replace("_", " "),
        category_name,
        donation.get("item_name") or "",
        donation.get("description") or "",
        donation.get("pickup_location") or "",
        donation.get("city") or "",
    ])
    ngo_texts = [
        " ".join([
            (ngo["accepted_modules"] or "").replace("_", " "),
            (ngo["accepted_categories"] or "").replace(",", " "),
            ngo["service_area"] or "",
            ngo["city"] or "",
            ngo["description"] or "",
        ])
        for ngo in ngos
    ]
    tfidf_scores = _compute_text_similarity(donation_text, ngo_texts)

    results = []
    for idx, ngo in enumerate(ngos):
        score = 0.0
        reasons = []
        breakdown = {}

        # 1. Module Compatibility (max 25 pts)
        accepted_mod = (ngo["accepted_modules"] or "both").lower()
        if accepted_mod == "both":
            mod_pts = 22
            reasons.append("Accepts both surplus food and calamity relief groceries.")
        elif accepted_mod == module_type:
            mod_pts = 25
            label = "surplus food" if module_type == "food_waste" else "calamity relief groceries"
            reasons.append(f"Specialises specifically in {label}.")
        else:
            mod_pts = 0
            reasons.append("Primary focus is a different donation module.")
        score += mod_pts
        breakdown["module"] = mod_pts

        # 2. Category Match (max 25 pts)
        accepted_cats = [
            c.strip().lower()
            for c in (ngo["accepted_categories"] or "").split(",")
            if c.strip()
        ]
        if category_name.lower() in accepted_cats:
            cat_pts = 25
            reasons.append(f"Directly accepts '{category_name}'.")
        elif any(category_name.lower() in c or c in category_name.lower() for c in accepted_cats if category_name):
            cat_pts = 15
            reasons.append(f"Partial match for '{category_name}'.")
        else:
            cat_pts = 3
            reasons.append(f"Category '{category_name}' is outside its primary list.")
        score += cat_pts
        breakdown["category"] = cat_pts

        # 3. Location / Service Area & Distance (max 25 pts)
        ngo_city = (ngo["city"] or "").strip().lower()
        service_area = (ngo["service_area"] or "").strip().lower()
        area_tokens = [t.strip() for t in service_area.split(",") if t.strip()]
        area_hit = any(tok in pickup_loc for tok in area_tokens if len(tok) >= 3)

        distance_km = haversine_km(d_lat, d_lng, ngo["latitude"], ngo["longitude"])
        if area_hit:
            loc_pts = 25
            reasons.append(f"Covers pickup neighbourhood ({ngo['service_area']}).")
        elif city and city == ngo_city:
            if distance_km is not None:
                if distance_km <= 5:
                    loc_pts = 23
                    reasons.append(f"Same city ({ngo['city']}) and approx. {distance_km:.1f} km away.")
                elif distance_km <= 12:
                    loc_pts = 19
                    reasons.append(f"Same city ({ngo['city']}) and approx. {distance_km:.1f} km away.")
                else:
                    loc_pts = 14
                    reasons.append(f"Operates in {ngo['city']} (approx. {distance_km:.1f} km away).")
            else:
                loc_pts = 17
                reasons.append(f"Operates in the same city ({ngo['city']}).")
        else:
            loc_pts = 4
            reasons.append(f"Located in a different service city ({ngo['city']}).")
        score += loc_pts
        breakdown["location"] = loc_pts

        # 4. Capacity Fit (max 15 pts)
        capacity = float(ngo["capacity_kg"] or 0)
        if capacity >= quantity and capacity > 0:
            cap_pts = 15
            reasons.append(f"Sufficient capacity ({capacity:g} kg) for this {quantity:g}-unit donation.")
        elif capacity >= quantity * 0.5 and capacity > 0:
            cap_pts = 9
            reasons.append(f"Partial capacity ({capacity:g} kg) — may coordinate split pickup.")
        else:
            cap_pts = 3
            reasons.append(f"Limited capacity ({capacity:g} kg) relative to donation size.")
        score += cap_pts
        breakdown["capacity"] = cap_pts

        # 5. Scikit-learn TF-IDF Text Similarity Bonus (max 10 pts)
        tfidf_raw = tfidf_scores[idx]
        sim_pts = round(tfidf_raw * 10, 1)
        if sim_pts >= 2.5:
            reasons.append(f"Profile keyword similarity (TF-IDF): {tfidf_raw * 100:.0f}%.")
        score += sim_pts
        breakdown["tfidf_similarity"] = sim_pts

        total_score = round(min(100.0, score), 1)
        if total_score >= 78:
            fit_label = "Strong Match"
        elif total_score >= 55:
            fit_label = "Good Match"
        else:
            fit_label = "Partial Match"

        results.append({
            "ngo_id": ngo["id"],
            "organization_name": ngo["organization_name"],
            "city": ngo["city"],
            "service_area": ngo["service_area"],
            "accepted_modules": ngo["accepted_modules"],
            "accepted_categories": ngo["accepted_categories"],
            "capacity_kg": ngo["capacity_kg"],
            "contact_person": ngo["contact_person"],
            "is_demo": bool(ngo["is_demo"]),
            "distance_km": round(distance_km, 1) if distance_km is not None else None,
            "score": total_score,
            "fit_label": fit_label,
            "reasons": reasons,
            "breakdown": breakdown,
            "tfidf_raw": round(tfidf_raw * 100, 1),
        })

    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:top_k]


def get_engine_info():
    """Return transparent metadata describing the current recommendation engine."""
    return {
        "mode": "Rule-Based Scoring + Scikit-learn TF-IDF Similarity" if SKLEARN_AVAILABLE else "Rule-Based Scoring Prototype",
        "sklearn_available": SKLEARN_AVAILABLE,
        "trained_model": False,
        "weights": {
            "Module Compatibility": 25,
            "Category Match": 25,
            "Location & Service Area": 25,
            "NGO Capacity Fit": 15,
            "TF-IDF Text Similarity (scikit-learn)": 10,
        },
        "note": (
            "No validated historical dataset is bundled yet, so this prototype uses transparent "
            "weights plus scikit-learn TF-IDF cosine similarity. It is ready to upgrade to a "
            "trained classifier/ranker once real pickup outcome data is collected."
        ),
    }
