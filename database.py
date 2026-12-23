"""
database.py
-----------
SQLite database setup, connection helper, and demonstration seed data
for the Smart Food Waste Reduction & Food Donation Platform.

Every table uses simple, clear SQL so a 3rd-semester engineering student
can easily read, explain, and modify it during project review.
"""

import os
import sqlite3
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "database")
# Support optional custom path (e.g. a mounted persistent disk on Render)
# while keeping the existing local default unchanged.
DB_PATH = os.environ.get("SQLITE_DB_PATH") or os.path.join(DB_DIR, "food_donation.db")


def get_db():
    """Open a SQLite connection with row access by column name and foreign keys on."""
    db_parent = os.path.dirname(os.path.abspath(DB_PATH))
    os.makedirs(db_parent, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create all required tables if they do not already exist and seed demo data."""
    conn = get_db()
    cursor = conn.cursor()
    # Enable WAL mode for safer concurrent reads/writes under a web server
    cursor.execute("PRAGMA journal_mode = WAL")

    cursor.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('donor', 'ngo')),
            phone TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS donors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            donor_type TEXT NOT NULL CHECK(donor_type IN ('restaurant', 'individual')),
            organization_name TEXT,
            address TEXT,
            city TEXT NOT NULL,
            pincode TEXT,
            latitude REAL,
            longitude REAL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS ngos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            organization_name TEXT NOT NULL,
            service_area TEXT NOT NULL,
            city TEXT NOT NULL,
            address TEXT,
            accepted_modules TEXT NOT NULL DEFAULT 'both',
            accepted_categories TEXT NOT NULL,
            capacity_kg REAL NOT NULL DEFAULT 100,
            contact_person TEXT,
            description TEXT,
            is_demo INTEGER NOT NULL DEFAULT 0,
            latitude REAL,
            longitude REAL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS donation_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            module_type TEXT NOT NULL CHECK(module_type IN ('food_waste', 'calamity_relief')),
            default_unit TEXT NOT NULL,
            perishability_level TEXT NOT NULL CHECK(perishability_level IN ('high', 'medium', 'low')),
            description TEXT
        );

        CREATE TABLE IF NOT EXISTS donations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            donation_code TEXT NOT NULL UNIQUE,
            donor_id INTEGER NOT NULL,
            module_type TEXT NOT NULL CHECK(module_type IN ('food_waste', 'calamity_relief')),
            category_id INTEGER NOT NULL,
            item_name TEXT NOT NULL,
            description TEXT,
            quantity REAL NOT NULL,
            unit TEXT NOT NULL,
            prepared_at TEXT,
            availability_hours REAL,
            storage_type TEXT,
            pickup_location TEXT NOT NULL,
            city TEXT NOT NULL,
            contact_phone TEXT NOT NULL,
            latitude REAL,
            longitude REAL,
            priority_level TEXT NOT NULL DEFAULT 'Medium',
            risk_score INTEGER NOT NULL DEFAULT 30,
            risk_notes TEXT,
            current_status TEXT NOT NULL DEFAULT 'Pending'
                CHECK(current_status IN ('Pending', 'Accepted', 'Collected', 'Delivered', 'Rejected')),
            assigned_ngo_id INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (donor_id) REFERENCES donors (id) ON DELETE CASCADE,
            FOREIGN KEY (category_id) REFERENCES donation_categories (id),
            FOREIGN KEY (assigned_ngo_id) REFERENCES ngos (id)
        );

        CREATE TABLE IF NOT EXISTS collection_status (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            donation_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            updated_by_user_id INTEGER,
            notes TEXT,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (donation_id) REFERENCES donations (id) ON DELETE CASCADE,
            FOREIGN KEY (updated_by_user_id) REFERENCES users (id)
        );

        CREATE TABLE IF NOT EXISTS delivery_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            donation_id INTEGER NOT NULL UNIQUE,
            ngo_id INTEGER NOT NULL,
            vehicle_label TEXT NOT NULL,
            driver_name TEXT,
            tracking_mode TEXT NOT NULL DEFAULT 'simulated'
                CHECK(tracking_mode IN ('simulated', 'esp32')),
            current_lat REAL,
            current_lng REAL,
            destination_lat REAL,
            destination_lng REAL,
            gps_status TEXT NOT NULL DEFAULT 'Simulated Route Ready',
            pickup_time TEXT,
            delivered_time TEXT,
            last_ping_at TEXT,
            FOREIGN KEY (donation_id) REFERENCES donations (id) ON DELETE CASCADE,
            FOREIGN KEY (ngo_id) REFERENCES ngos (id)
        );

        CREATE TABLE IF NOT EXISTS contact_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            subject TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )

    # Seed donation categories if empty
    cat_count = cursor.execute("SELECT COUNT(*) FROM donation_categories").fetchone()[0]
    if cat_count == 0:
        categories = [
            # Food Waste Management (Restaurants & food businesses)
            ("Cooked Meals", "food_waste", "meals", "high", "Freshly prepared rice, curries, breads, or plated meals."),
            ("Bakery & Breads", "food_waste", "kg", "medium", "Unsold loaves, buns, pastries, and baked items."),
            ("Fruits & Vegetables", "food_waste", "kg", "medium", "Fresh produce suitable for community kitchens."),
            ("Packaged Ready Food", "food_waste", "packs", "low", "Sealed, labelled food items within safe use-by window."),
            ("Dairy & Beverages", "food_waste", "litres", "high", "Chilled milk, curd, juices, and perishable drinks."),
            ("Buffet / Catering Surplus", "food_waste", "kg", "high", "Untouched surplus trays from events or banquets."),
            # Natural Calamity Relief Management (Individual donors)
            ("Rice", "calamity_relief", "kg", "low", "Sealed bags of raw rice for relief food kits."),
            ("Wheat", "calamity_relief", "kg", "low", "Whole wheat or atta packets for emergency kitchens."),
            ("Pulses", "calamity_relief", "kg", "low", "Dal, lentils, chickpeas, and dry beans."),
            ("Sugar", "calamity_relief", "kg", "low", "Packed sugar for nutrition and community kitchens."),
            ("Other essential groceries", "calamity_relief", "kits", "low", "Cooking oil, salt, biscuits, dry milk, ORS, or ration kits."),
        ]
        cursor.executemany(
            """
            INSERT INTO donation_categories (name, module_type, default_unit, perishability_level, description)
            VALUES (?, ?, ?, ?, ?)
            """,
            categories,
        )

    # Seed demonstration users, donors, NGOs, donations, and deliveries if empty
    user_count = cursor.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count == 0:
        _seed_demo_data(cursor)

    conn.commit()
    conn.close()


def _seed_demo_data(cursor):
    """Insert clearly labelled demonstration records for project review & testing."""
    now = datetime.now()

    def ts(hours_ago=0):
        return (now - timedelta(hours=hours_ago)).strftime("%Y-%m-%d %H:%M:%S")

    demo_pw = generate_password_hash("demo1234")

    # 1. Sample Donor Users (1 restaurant, 1 individual)
    cursor.execute(
        "INSERT INTO users (name, email, password_hash, role, phone, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        ("Ananya Sharma", "restaurant@demo.local", demo_pw, "donor", "+91-98765-11001", ts(120)),
    )
    rest_user_id = cursor.lastrowid
    cursor.execute(
        """
        INSERT INTO donors (user_id, donor_type, organization_name, address, city, pincode, latitude, longitude)
        VALUES (?, 'restaurant', ?, ?, ?, ?, ?, ?)
        """,
        (
            rest_user_id,
            "Green Leaf Bistro (Demo)",
            "18 MG Road, Indiranagar",
            "Bengaluru",
            "560038",
            12.9719,
            77.6412,
        ),
    )
    rest_donor_id = cursor.lastrowid

    cursor.execute(
        "INSERT INTO users (name, email, password_hash, role, phone, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        ("Rohan Verma", "individual@demo.local", demo_pw, "donor", "+91-98765-11002", ts(96)),
    )
    ind_user_id = cursor.lastrowid
    cursor.execute(
        """
        INSERT INTO donors (user_id, donor_type, organization_name, address, city, pincode, latitude, longitude)
        VALUES (?, 'individual', ?, ?, ?, ?, ?, ?)
        """,
        (
            ind_user_id,
            "Individual Citizen Donor",
            "42 4th Cross, Jayanagar",
            "Bengaluru",
            "560041",
            12.9308,
            77.5838,
        ),
    )
    ind_donor_id = cursor.lastrowid

    # 2. Sample NGOs (clearly marked as demonstration organisations)
    demo_ngos = [
        (
            "Meera Nair",
            "ngo@demo.local",
            "+91-98450-22001",
            "Annapurna Care Collective (Demo)",
            "Indiranagar, Koramangala, Ulsoor",
            "Bengaluru",
            "24 Cambridge Road, Ulsoor",
            "both",
            "Cooked Meals,Bakery & Breads,Fruits & Vegetables,Buffet / Catering Surplus,Rice,Pulses",
            250.0,
            "Meera Nair",
            "Sample community kitchen NGO redistributing surplus meals and essential dry rations to shelters.",
            12.9817,
            77.6285,
        ),
        (
            "Karthik Rao",
            "hope@demo.local",
            "+91-98450-22002",
            "HopeKitchen Foundation (Demo)",
            "MG Road, Shivajinagar, Hebbal",
            "Bengaluru",
            "11 St. Marks Road, Shanthala Nagar",
            "food_waste",
            "Cooked Meals,Bakery & Breads,Packaged Ready Food,Dairy & Beverages,Buffet / Catering Surplus",
            180.0,
            "Karthik Rao",
            "Sample food-rescue NGO focused on fast pickup of cooked meals and bakery surplus from restaurants.",
            12.9716,
            77.5999,
        ),
        (
            "Priya Menon",
            "sahayata@demo.local",
            "+91-98450-22003",
            "Sahayata Relief Network (Demo)",
            "Jayanagar, BTM Layout, Electronic City",
            "Bengaluru",
            "77 9th Main, Jayanagar 3rd Block",
            "calamity_relief",
            "Rice,Wheat,Pulses,Sugar,Other essential groceries",
            600.0,
            "Priya Menon",
            "Sample disaster-relief network packing rice, wheat, pulses, and dry grocery kits for flood-affected zones.",
            12.9279,
            77.5937,
        ),
        (
            "Arjun Kulkarni",
            "greenplate@demo.local",
            "+91-98450-22004",
            "GreenPlate Community Trust (Demo)",
            "Whitefield, Marathahalli, Bellandur",
            "Bengaluru",
            "15 ITPL Main Road, Whitefield",
            "both",
            "Cooked Meals,Fruits & Vegetables,Packaged Ready Food,Rice,Wheat,Other essential groceries",
            320.0,
            "Arjun Kulkarni",
            "Sample hybrid NGO coordinating both daily surplus food pickup and regional grocery drives.",
            12.9698,
            77.7499,
        ),
    ]

    ngo_ids = []
    ngo_user_ids = []
    for (
        person,
        email,
        phone,
        org_name,
        service_area,
        city,
        address,
        accepted_modules,
        accepted_categories,
        capacity_kg,
        contact_person,
        description,
        lat,
        lng,
    ) in demo_ngos:
        cursor.execute(
            "INSERT INTO users (name, email, password_hash, role, phone, created_at) VALUES (?, ?, ?, 'ngo', ?, ?)",
            (person, email, demo_pw, phone, ts(180)),
        )
        uid = cursor.lastrowid
        ngo_user_ids.append(uid)
        cursor.execute(
            """
            INSERT INTO ngos (
                user_id, organization_name, service_area, city, address,
                accepted_modules, accepted_categories, capacity_kg,
                contact_person, description, is_demo, latitude, longitude
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                uid,
                org_name,
                service_area,
                city,
                address,
                accepted_modules,
                accepted_categories,
                capacity_kg,
                contact_person,
                description,
                lat,
                lng,
            ),
        )
        ngo_ids.append(cursor.lastrowid)

    # Map category name -> id
    cat_map = {
        row["name"]: row["id"]
        for row in cursor.execute("SELECT id, name FROM donation_categories").fetchall()
    }

    # 3. Sample Donations (mix of Food Waste and Natural Calamity Relief, across statuses)
    sample_donations = [
        (
            "FD-DEMO-101",
            rest_donor_id,
            "food_waste",
            cat_map["Cooked Meals"],
            "Vegetable Pulao & Dal Trays",
            "Freshly prepared untouched lunch trays from afternoon service. Kept covered in insulated containers.",
            45.0,
            "meals",
            ts(1.5),
            3.5,
            "Hot / Insulated",
            "18 MG Road, Indiranagar, Bengaluru",
            "Bengaluru",
            "+91-98765-11001",
            12.9719,
            77.6412,
            "High",
            78,
            "Cooked meal with short remaining pickup window (3.5 hrs). Prioritise immediate collection.",
            "Pending",
            None,
            ts(1.2),
        ),
        (
            "FD-DEMO-102",
            rest_donor_id,
            "food_waste",
            cat_map["Bakery & Breads"],
            "Whole Wheat Loaves & Dinner Rolls",
            "End-of-day surplus bakery stock sealed in food-grade paper bags.",
            18.0,
            "kg",
            ts(5),
            18.0,
            "Room Temp / Packaged",
            "18 MG Road, Indiranagar, Bengaluru",
            "Bengaluru",
            "+91-98765-11001",
            12.9719,
            77.6412,
            "Medium",
            44,
            "Moderate shelf life. Schedule same-day or next-morning pickup.",
            "Collected",
            ngo_ids[0],
            ts(4),
        ),
        (
            "FD-DEMO-103",
            rest_donor_id,
            "food_waste",
            cat_map["Fruits & Vegetables"],
            "Fresh Seasonal Vegetables Crate",
            "Surplus carrots, tomatoes, and beans from kitchen prep. Uncut and refrigerated.",
            30.0,
            "kg",
            ts(10),
            36.0,
            "Refrigerated",
            "18 MG Road, Indiranagar, Bengaluru",
            "Bengaluru",
            "+91-98765-11001",
            12.9719,
            77.6412,
            "Low",
            28,
            "Refrigerated produce with extended freshness window.",
            "Delivered",
            ngo_ids[1],
            ts(28),
        ),
        (
            "CR-DEMO-201",
            ind_donor_id,
            "calamity_relief",
            cat_map["Rice"],
            "Sealed Sona Masoori Rice Bags",
            "Five 10 kg sealed dry rice bags contributed for flood relief ration kits.",
            50.0,
            "kg",
            None,
            720.0,
            "Dry / Sealed",
            "42 4th Cross, Jayanagar, Bengaluru",
            "Bengaluru",
            "+91-98765-11002",
            12.9308,
            77.5838,
            "Low",
            12,
            "Sealed dry staple suitable for long-term storage and emergency relief kits.",
            "Accepted",
            ngo_ids[2],
            ts(6),
        ),
        (
            "CR-DEMO-202",
            ind_donor_id,
            "calamity_relief",
            cat_map["Pulses"],
            "Toor Dal & Moong Dal Packets",
            "Assorted unopened 1 kg lentil packets for community relief kitchens.",
            25.0,
            "kg",
            None,
            720.0,
            "Dry / Sealed",
            "42 4th Cross, Jayanagar, Bengaluru",
            "Bengaluru",
            "+91-98765-11002",
            12.9308,
            77.5838,
            "Low",
            10,
            "Low spoilage risk dry grocery item; ideal for bulk kit assembly.",
            "Pending",
            None,
            ts(3),
        ),
        (
            "CR-DEMO-203",
            ind_donor_id,
            "calamity_relief",
            cat_map["Other essential groceries"],
            "Family Relief Ration Kits (Oil, Salt, Sugar, Biscuits)",
            "Ten pre-packed dry essential kits ready for flood relief dispatch.",
            10.0,
            "kits",
            None,
            720.0,
            "Dry / Sealed",
            "42 4th Cross, Jayanagar, Bengaluru",
            "Bengaluru",
            "+91-98765-11002",
            12.9308,
            77.5838,
            "Low",
            14,
            "Packaged essential kits with minimal spoilage risk.",
            "Delivered",
            ngo_ids[2],
            ts(52),
        ),
    ]

    donation_ids = {}
    for row in sample_donations:
        (
            code,
            donor_id,
            module_type,
            cat_id,
            item_name,
            desc,
            qty,
            unit,
            prepared_at,
            avail_hrs,
            storage,
            pickup_loc,
            city,
            phone,
            lat,
            lng,
            priority,
            risk_score,
            risk_notes,
            status,
            assigned_ngo,
            created_at,
        ) = row
        cursor.execute(
            """
            INSERT INTO donations (
                donation_code, donor_id, module_type, category_id, item_name, description,
                quantity, unit, prepared_at, availability_hours, storage_type,
                pickup_location, city, contact_phone, latitude, longitude,
                priority_level, risk_score, risk_notes, current_status, assigned_ngo_id,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code,
                donor_id,
                module_type,
                cat_id,
                item_name,
                desc,
                qty,
                unit,
                prepared_at,
                avail_hrs,
                storage,
                pickup_loc,
                city,
                phone,
                lat,
                lng,
                priority,
                risk_score,
                risk_notes,
                status,
                assigned_ngo,
                created_at,
                created_at,
            ),
        )
        donation_ids[code] = cursor.lastrowid

    # 4. Status history entries
    status_logs = [
        (donation_ids["FD-DEMO-101"], "Pending", rest_user_id, "Donation submitted via Food Waste Management module.", ts(1.2)),
        (donation_ids["FD-DEMO-102"], "Pending", rest_user_id, "Bakery surplus logged for evening rescue.", ts(4)),
        (donation_ids["FD-DEMO-102"], "Accepted", ngo_user_ids[0], "Accepted by Annapurna Care Collective (Demo).", ts(3)),
        (donation_ids["FD-DEMO-102"], "Collected", ngo_user_ids[0], "Picked up by demo rescue van KA-01-DEMO-42.", ts(1.5)),
        (donation_ids["FD-DEMO-103"], "Pending", rest_user_id, "Fresh vegetables submitted.", ts(28)),
        (donation_ids["FD-DEMO-103"], "Accepted", ngo_user_ids[1], "Accepted by HopeKitchen Foundation (Demo).", ts(26)),
        (donation_ids["FD-DEMO-103"], "Collected", ngo_user_ids[1], "Crate collected from kitchen dock.", ts(24)),
        (donation_ids["FD-DEMO-103"], "Delivered", ngo_user_ids[1], "Delivered to community kitchen distribution centre.", ts(22)),
        (donation_ids["CR-DEMO-201"], "Pending", ind_user_id, "Flood relief rice donation submitted.", ts(6)),
        (donation_ids["CR-DEMO-201"], "Accepted", ngo_user_ids[2], "Accepted by Sahayata Relief Network (Demo).", ts(4.5)),
        (donation_ids["CR-DEMO-202"], "Pending", ind_user_id, "Dry pulses posted for relief coordination.", ts(3)),
        (donation_ids["CR-DEMO-203"], "Pending", ind_user_id, "Ten relief ration kits registered.", ts(52)),
        (donation_ids["CR-DEMO-203"], "Accepted", ngo_user_ids[2], "Assigned to Jayanagar relief collection drive.", ts(48)),
        (donation_ids["CR-DEMO-203"], "Collected", ngo_user_ids[2], "Collected by relief volunteer team.", ts(44)),
        (donation_ids["CR-DEMO-203"], "Delivered", ngo_user_ids[2], "Dispatched to community relief camp.", ts(40)),
    ]
    cursor.executemany(
        """
        INSERT INTO collection_status (donation_id, status, updated_by_user_id, notes, updated_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        status_logs,
    )

    # 5. Delivery Records (linked to simulated GPS tracking)
    deliveries = [
        (
            donation_ids["FD-DEMO-102"],
            ngo_ids[0],
            "Rescue Van #1 (KA-01-DEMO-42)",
            "Suresh Kumar (Demo)",
            "simulated",
            12.9768,
            77.6348,
            12.9817,
            77.6285,
            "Simulated In-Transit",
            ts(1.5),
            None,
            ts(0.1),
        ),
        (
            donation_ids["CR-DEMO-201"],
            ngo_ids[2],
            "Relief Utility #2 (KA-05-DEMO-19)",
            "Deepak Gowda (Demo)",
            "simulated",
            12.9308,
            77.5838,
            12.9279,
            77.5937,
            "Simulated Dispatch Ready",
            None,
            None,
            ts(0.2),
        ),
        (
            donation_ids["FD-DEMO-103"],
            ngo_ids[1],
            "Rescue Van #3 (KA-03-DEMO-08)",
            "Manjunath R (Demo)",
            "simulated",
            12.9716,
            77.5999,
            12.9716,
            77.5999,
            "Simulated Completed",
            ts(24),
            ts(22),
            ts(22),
        ),
    ]
    cursor.executemany(
        """
        INSERT INTO delivery_records (
            donation_id, ngo_id, vehicle_label, driver_name, tracking_mode,
            current_lat, current_lng, destination_lat, destination_lng,
            gps_status, pickup_time, delivered_time, last_ping_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        deliveries,
    )
