"""
food_risk.py
------------
Food-risk review and pickup prioritisation module.

HONEST DISCLOSURE:
This prototype uses a transparent, explainable rule-based scoring system
instead of pretending to be a trained medical or food-safety AI model.
Food safety inspection always remains the responsibility of the donor and
receiving NGO. In future iterations, historical validated inspection logs
can be used to train a Scikit-learn classifier on top of this feature schema.
"""


def evaluate_food_risk(
    module_type,
    category_name,
    perishability_level="medium",
    availability_hours=None,
    storage_type="Room Temp / Packaged",
    quantity=1.0,
):
    """
    Calculate a simple 0-100 urgency/risk score and return:
      - score: int (0 = very low risk, 100 = urgent attention)
      - priority_level: 'High', 'Medium', or 'Low'
      - explanation: clear human-readable summary
      - factors: list of individual rule contributions for transparency
      - advisory: safety reminder
    """
    score = 0
    factors = []

    # 1. Module baseline
    if module_type == "calamity_relief":
        score += 10
        factors.append({
            "factor": "Donation Module",
            "value": "Natural Calamity Relief (dry groceries)",
            "points": 10,
            "note": "Dry groceries typically have longer shelf life and lower spoilage urgency."
        })
    else:
        score += 22
        factors.append({
            "factor": "Donation Module",
            "value": "Food Waste Management (surplus food)",
            "points": 22,
            "note": "Surplus food requires quicker coordination than dry ration staples."
        })

    # 2. Category perishability
    p_level = (perishability_level or "medium").lower()
    if p_level == "high":
        score += 30
        factors.append({
            "factor": "Category Perishability",
            "value": f"High ({category_name})",
            "points": 30,
            "note": "Cooked meals, dairy, and catering trays spoil fastest."
        })
    elif p_level == "medium":
        score += 16
        factors.append({
            "factor": "Category Perishability",
            "value": f"Medium ({category_name})",
            "points": 16,
            "note": "Bakery items and fresh produce should be collected promptly."
        })
    else:
        score += 4
        factors.append({
            "factor": "Category Perishability",
            "value": f"Low ({category_name})",
            "points": 4,
            "note": "Sealed or dry items remain stable longer."
        })

    # 3. Remaining availability window (hours)
    if availability_hours is not None and availability_hours != "":
        try:
            hours = float(availability_hours)
        except (TypeError, ValueError):
            hours = 24.0

        if hours <= 4:
            score += 30
            factors.append({
                "factor": "Pickup Window",
                "value": f"{hours:g} hours remaining",
                "points": 30,
                "note": "Very short pickup window — assign the closest NGO immediately."
            })
        elif hours <= 12:
            score += 18
            factors.append({
                "factor": "Pickup Window",
                "value": f"{hours:g} hours remaining",
                "points": 18,
                "note": "Same-day pickup is recommended."
            })
        elif hours <= 48:
            score += 8
            factors.append({
                "factor": "Pickup Window",
                "value": f"{hours:g} hours remaining",
                "points": 8,
                "note": "Schedule pickup within the next day or two."
            })
        else:
            score += 2
            factors.append({
                "factor": "Pickup Window",
                "value": f"{hours:g} hours remaining",
                "points": 2,
                "note": "Extended shelf life allows planned relief batching."
            })

    # 4. Storage condition
    storage_lower = (storage_type or "").lower()
    if "hot" in storage_lower or "open" in storage_lower or "ambient" in storage_lower:
        score += 12
        factors.append({
            "factor": "Storage Condition",
            "value": storage_type,
            "points": 12,
            "note": "Warm or unsealed storage increases temperature-zone sensitivity."
        })
    elif "refrigerated" in storage_lower or "chilled" in storage_lower:
        score += 6
        factors.append({
            "factor": "Storage Condition",
            "value": storage_type,
            "points": 6,
            "note": "Chilled storage slows spoilage; maintain cold chain during transit."
        })
    else:
        score += 2
        factors.append({
            "factor": "Storage Condition",
            "value": storage_type or "Dry / Sealed",
            "points": 2,
            "note": "Sealed dry packaging lowers immediate spoilage risk."
        })

    # 5. Volume consideration (large perishable loads need faster dispatch planning)
    try:
        qty = float(quantity)
    except (TypeError, ValueError):
        qty = 1.0
    if qty >= 50 and module_type == "food_waste":
        score += 6
        factors.append({
            "factor": "Batch Quantity",
            "value": f"{qty:g} units (large surplus)",
            "points": 6,
            "note": "Larger perishable batches benefit from high-capacity NGO assignment."
        })

    # Clamp score to 0..100
    score = max(0, min(100, int(round(score))))

    if score >= 65:
        priority_level = "High"
        explanation = (
            "High pickup priority due to perishable category and/or short remaining window. "
            "Dispatch the nearest available NGO as soon as possible."
        )
        advisory = (
            "Safety Reminder: Inspect smell, temperature, and container seal before handover. "
            "Final food-safety responsibility rests with the donor and receiving NGO."
        )
    elif score >= 35:
        priority_level = "Medium"
        explanation = (
            "Moderate priority. Coordinate same-day or scheduled pickup to maintain quality "
            "and avoid spoilage."
        )
        advisory = (
            "Safety Reminder: Keep food covered and verify handling time at pickup. "
            "This score is a rule-based prioritisation aid, not a laboratory safety test."
        )
    else:
        priority_level = "Low"
        explanation = (
            "Low spoilage risk. Suitable for planned route batching or community relief kit storage."
        )
        advisory = (
            "Safety Reminder: Check packaging integrity and printed expiry dates before distribution."
        )

    return {
        "score": score,
        "priority_level": priority_level,
        "explanation": explanation,
        "factors": factors,
        "advisory": advisory,
        "method": "Rule-Based Prototype (Explainable Scoring — Not a Trained AI Model)",
    }
