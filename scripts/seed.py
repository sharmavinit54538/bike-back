"""
Idempotent database seed script populating MotoParts with frontend catalog,
motorcycle hierarchy, warehouses, suppliers, coupons, shipping rules, CMS pages,
and demo Customer, Admin, and Delivery accounts.

Usage:
    python -m scripts.seed
"""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select

from app.core.security import hash_password
from app.database.session import get_db_context
from app.models.cart import Coupon
from app.models.catalog import (
    BikeBrand,
    BikeModel,
    BikeVariant,
    BikeYear,
    Brand,
    Category,
    CustomerBike,
    Product,
    ProductCompatibility,
    ProductImage,
    ProductSpecification,
)
from app.models.content_system import (
    Banner,
    CMSPage,
    ServiceablePostcode,
    ShippingZone,
    StoreSetting,
    TaxSetting,
)
from app.models.enums import (
    AddressType,
    BannerPosition,
    CompatibilityStatus,
    CouponType,
    UserRole,
    UserStatus,
)
from app.models.inventory import Inventory, Supplier, Warehouse
from app.models.user import Address, CustomerProfile, DeliveryProfile, User
from app.utils.helpers import make_slug

CATEGORIES_DATA = [
    ("engine-parts", "Engine Parts", "Pistons, cylinder kits, gaskets, valves, and camshafts.", "/images/engine.svg", "Cog"),
    ("brake-parts", "Brake Pads & Brake Systems", "Sintered brake pads, floating rotors, and master cylinders.", "/images/brake.svg", "Disc"),
    ("clutch-parts", "Clutch Plates", "Slipper clutches, friction plates, steel plates, and springs.", "/images/engine.svg", "Settings"),
    ("chain-sprocket", "Chain & Sprocket Kits", "O-ring & X-ring drive chains, CNC rear sprockets, and pinions.", "/images/chain.svg", "Link"),
    ("air-filters", "Air Filters", "High-flow cotton gauze performance filters and OEM elements.", "/images/engine.svg", "Wind"),
    ("oil-filters", "Oil Filters", "OEM paper-pleated oil filter cartridges and O-ring kits.", "/images/engine.svg", "Filter"),
    ("spark-plugs", "Spark Plugs", "Iridium IX, Laser Iridium, and OEM twin-spark plugs.", "/images/electrical.svg", "Zap"),
    ("suspension", "Suspension & Shock Absorbers", "USD fork seals, monoshocks, fork oils, and preload adjusters.", "/images/suspension.svg", "ArrowUpDown"),
    ("electrical-parts", "Electrical Parts", "Stator coils, RR units, ignition coils, and wiring harnesses.", "/images/electrical.svg", "Zap"),
    ("headlights", "Headlights & Indicators", "LED projector headlights, fog lamps, and DRL indicators.", "/images/electrical.svg", "Sun"),
    ("batteries", "Batteries", "AGM VRLA and lithium-ion motorcycle batteries.", "/images/electrical.svg", "BatteryCharging"),
    ("tyres-wheels", "Tyres & Tubes", "Radial sport tyres, dual-sport knobbies, and heavy-duty tubes.", "/images/chain.svg", "CircleDot"),
    ("bearings", "Bearings", "Steering cone sets, wheel bearings, and swingarm bushes.", "/images/engine.svg", "Circle"),
    ("cables-controls", "Cables & Controls", "Clutch cables, throttle cables, levers, and handlebar controls.", "/images/engine.svg", "Cable"),
    ("body-parts", "Body Panels", "Fairings, crash guards, windshields, and frame sliders.", "/images/suspension.svg", "Shield"),
    ("mirrors", "Mirrors", "CNC bar-end mirrors, touring mirrors, and OEM stalks.", "/images/brake.svg", "Eye"),
    ("exhaust-system", "Exhaust Parts", "Slip-on mufflers, headers, gaskets, and exhaust wraps.", "/images/suspension.svg", "Flame"),
    ("fuel-system", "Fuel System", "Fuel injectors, fuel pumps, throttle bodies, and fuel filters.", "/images/electrical.svg", "Fuel"),
    ("lubricants", "Lubricants & Engine Oils", "100% synthetic engine oils, chain lubes, and brake fluids.", "/images/engine.svg", "Droplets"),
    ("riding-accessories", "Bike Accessories", "Phone mounts, tank bags, saddle stays, and grips.", "/images/brake.svg", "Compass"),
    ("genuine-oem", "Genuine OEM Spare Parts", "Factory-certified OEM replacement parts.", "/images/engine.svg", "ShieldCheck"),
    ("aftermarket-parts", "Aftermarket Spare Parts", "High-performance aftermarket upgrades and spares.", "/images/suspension.svg", "Wrench"),
]

PART_BRANDS_DATA = [
    ("brembo", "Brembo", "World-leading Italian braking systems, sintered pads, and radial master cylinders.", False),
    ("motul", "Motul", "French high-performance synthetic lubricants, 7100/300V engine oils, and chain care.", False),
    ("ngk", "NGK Spark Plugs", "Precision Iridium IX and Laser Iridium spark plugs for optimal combustion.", True),
    ("rolon", "Rolon", "India's trusted OEM brass O-ring and X-ring chain & sprocket kits.", True),
    ("re-genuine", "Royal Enfield Genuine", "Factory-certified OEM spare parts and touring accessories for Royal Enfield motorcycles.", True),
    ("ktm-powerparts", "KTM Genuine", "Official KTM & Bajaj factory replacement parts and Ready to Race upgrades.", True),
    ("bmc", "BMC Air Filters", "Washable high-flow cotton air filters engineered in Italy for maximum airflow.", False),
    ("bosch", "Bosch Automotive", "OEM fuel injectors, ABS sensors, relays, and ignition components.", True),
    ("amaron", "Amaron Pro Bike Rider", "Zero-maintenance VRLA AGM motorcycle batteries with 48-month warranty.", False),
    ("apollo", "Apollo Alpha", "Steel-belted radial sport-touring tyres engineered for Indian highways.", False),
    ("akrapovic", "Akrapovic", "Titanium and carbon-fiber slip-on exhaust systems for weight savings and sound.", False),
    ("skf", "SKF", "Precision ball bearings, tapered steering cone sets, and fork oil seals.", True),
]

BIKE_TREE_DATA = [
    ("royal-enfield", "Royal Enfield", [
        ("re-classic-350", "Classic 350", [(2024, [("Halcyon Dual Channel", "349cc J-Series", 349), ("Signals / Dark", "349cc J-Series", 349)]), (2023, [("Redditch Single Channel", "349cc J-Series", 349)]), (2021, [("BS6 UCE", "346cc UCE", 346)])]),
        ("re-himalayan-450", "Himalayan 450", [(2024, [("Kaza Brown / Slate", "452cc Sherpa", 452), ("Kamet White Tubeless", "452cc Sherpa", 452)])]),
        ("re-interceptor-650", "Interceptor 650", [(2024, [("Alloy / Black Ray", "648cc Parallel Twin", 648)]), (2022, [("Spoke Wheel BS6", "648cc Parallel Twin", 648)])]),
        ("re-hunter-350", "Hunter 350", [(2024, [("Metro Dapper", "349cc J-Series", 349)])]),
    ]),
    ("ktm", "KTM", [
        ("ktm-duke-390", "390 Duke", [(2024, [("Gen 3 LC4c", "398.6cc Single", 399)]), (2022, [("BS6 Quickshifter+", "373.2cc Single", 373)])]),
        ("ktm-rc-390", "RC 390", [(2024, [("GP Edition", "373.2cc Single", 373)])]),
        ("ktm-adv-390", "390 Adventure", [(2024, [("Spoke Wheel X", "373.2cc Single", 373)])]),
    ]),
    ("bajaj", "Bajaj", [
        ("bajaj-dominar-400", "Dominar 400", [(2024, [("UG Touring", "373.3cc Triple Spark", 373)])]),
        ("bajaj-pulsar-ns200", "Pulsar NS200", [(2024, [("LED USD Fork", "199.5cc DTS-i", 200)])]),
        ("bajaj-pulsar-rs200", "Pulsar RS200", [(2023, [("Dual Channel ABS", "199.5cc FI", 200)])]),
    ]),
    ("yamaha", "Yamaha", [
        ("yamaha-r15-v4", "YZF R15 V4", [(2024, [("R15M Quickshifter", "155cc VVA", 155), ("Racing Blue", "155cc VVA", 155)])]),
        ("yamaha-mt15", "MT-15 V2", [(2024, [("Deluxe Dual ABS", "155cc VVA", 155)])]),
        ("yamaha-fz-s", "FZ-S Fi V4", [(2024, [("TCS Deluxe", "149cc SOHC", 149)])]),
    ]),
    ("tvs", "TVS", [
        ("tvs-rr310", "Apache RR 310", [(2024, [("BTO Dynamic Kit", "312.2cc Reverse Inclined", 312)])]),
        ("tvs-rtr-200", "Apache RTR 200 4V", [(2024, [("Dual Channel ABS", "197.75cc Oil Cooled", 198)])]),
        ("tvs-ronin", "Ronin", [(2024, [("TD Special Edition", "225.9cc", 226)])]),
    ]),
    ("honda", "Honda", [
        ("honda-cb350", "Hness CB350", [(2024, [("DLX Pro Chrome", "348.36cc", 348)])]),
        ("honda-cb300r", "CB300R", [(2024, [("Neo Sports Cafe", "286.01cc", 286)])]),
        ("honda-hornet-2", "Hornet 2.0", [(2024, [("OBD2", "184.4cc", 184)])]),
    ]),
    ("hero", "Hero", [
        ("hero-xpulse-200", "XPulse 200 4V", [(2024, [("Pro Rally Edition", "199.6cc 4V", 200)])]),
        ("hero-karizma-xmr", "Karizma XMR", [(2024, [("DOHC Liquid Cooled", "210cc", 210)])]),
    ]),
    ("suzuki", "Suzuki", [
        ("suzuki-vstrom-sx", "V-Strom SX", [(2024, [("250cc Adventure", "249cc SOCS", 249)])]),
        ("suzuki-gixxer-sf250", "Gixxer SF 250", [(2024, [("MotoGP Edition", "249cc SOCS", 249)])]),
    ]),
    ("jawa", "Jawa", [
        ("jawa-42-bobber", "42 Bobber", [(2024, [("Black Mirror", "334cc", 334)])]),
        ("jawa-perak", "Perak", [(2024, [("Stealth Matte", "334cc", 334)])]),
    ]),
    ("yezdi", "Yezdi", [
        ("yezdi-adventure", "Adventure", [(2024, [("Tornado Black", "334cc", 334)])]),
        ("yezdi-scrambler", "Scrambler", [(2024, [("Fire Orange", "334cc", 334)])]),
    ]),
    ("kawasaki", "Kawasaki", [
        ("kawasaki-ninja-300", "Ninja 300", [(2024, [("Lime Green KRT", "296cc Parallel Twin", 296)])]),
        ("kawasaki-z900", "Z900", [(2024, [("Metallic Spark Black", "948cc Inline-4", 948)])]),
    ]),
    ("triumph", "Triumph", [
        ("triumph-speed-400", "Speed 400", [(2024, [("Carnival Red", "398.15cc TR-Series", 398)])]),
        ("triumph-scrambler-400x", "Scrambler 400 X", [(2024, [("Matt Khaki Green", "398.15cc TR-Series", 398)])]),
    ]),
    ("bmw-motorrad", "BMW Motorrad", [
        ("bmw-g310r", "G 310 R", [(2024, [("Style Sport", "313cc", 313)])]),
        ("bmw-g310gs", "G 310 GS", [(2024, [("Style Rallye", "313cc", 313)])]),
    ]),
]

CORE_PRODUCTS = [
    ("MP-BRM-001", "Brembo Sintered Front Brake Pads (SA Compound)", "High-friction sintered road & track front brake pads with superior thermal stability.", "brembo", "brake-parts", "/images/brake.svg", 2890, 3400, 24, False, "07BB37SA", 4.9, 142, False, True, True, 12, "ktm", "ktm-duke-390", 2024, {"Compound": "Sintered Metal", "Position": "Front Caliper", "Operating Temp": "Up to 650C", "Origin": "Italy"}),
    ("MP-MOT-002", "Motul 7100 4T 10W-50 100% Synthetic Engine Oil (1.5L)", "Ester-technology fully synthetic 4-stroke motorcycle oil for high-revving engines.", "motul", "lubricants", "/images/engine.svg", 1395, 1550, 68, False, None, 4.8, 310, False, True, True, 0, "ktm", "ktm-duke-390", 2024, {"Viscosity": "10W-50", "Standard": "API SN / JASO MA2", "Volume": "1.5 Litres"}),
    ("MP-ROL-003", "Rolon Brass X-Ring Chain & Sprocket Kit (42T/15T)", "Heavy-duty brass-plated X-ring drive chain with hardened steel sprockets.", "rolon", "chain-sprocket", "/images/chain.svg", 2650, 3100, 19, True, "RLN-RE-350X", 4.7, 185, False, True, True, 6, "royal-enfield", "re-classic-350", 2024, {"Pitch": "520", "Links": "104L", "Rear Teeth": "42T", "Front Teeth": "15T"}),
    ("MP-NGK-004", "NGK Iridium IX Spark Plug (CR8EIX)", "Laser-welded iridium center electrode for sharper throttle response.", "ngk", "electrical-parts", "/images/electrical.svg", 780, 920, 55, False, "CR8EIX-4218", 4.9, 224, False, False, True, 12, "yamaha", "yamaha-r15-v4", 2024, {"Thread Size": "10mm", "Reach": "19mm", "Electrode": "Iridium"}),
    ("MP-REG-005", "Royal Enfield Genuine Oil Filter & O-Ring Kit (J-Series)", "Factory OEM paper-pleated oil filter element with Viton sealing O-rings.", "re-genuine", "engine-parts", "/images/engine.svg", 185, 210, 140, True, "RAL00047/A", 4.8, 412, False, False, True, 6, "royal-enfield", "re-classic-350", 2024, {"Type": "Cartridge Element", "Fitment": "J-Series 349cc"}),
    ("MP-KTM-101", "KTM Genuine Forged Piston & Ring Kit (89mm)", "OEM high-compression forged aluminum piston with low-friction rings.", "ktm-powerparts", "engine-parts", "/images/engine.svg", 4850, 5400, 14, True, "90230007000", 4.9, 64, False, True, False, 6, "ktm", "ktm-duke-390", 2024, {"Bore": "89mm", "Material": "Forged Aluminum"}),
    ("MP-REG-102", "Royal Enfield Complete Engine Gasket & Seal Kit", "Full top-end and bottom-end OEM gasket set.", "re-genuine", "engine-parts", "/images/engine.svg", 1150, 1350, 32, True, "1480021/A", 4.7, 92, False, False, False, 6, "royal-enfield", "re-classic-350", 2024, {"Material": "MLS / Viton", "Pieces": "14"}),
    ("MP-BSH-103", "Heavy-Duty Silent Cam Timing Chain (114L)", "Heat-treated silent timing chain for rattle-free valvetrain operation.", "rolon", "engine-parts", "/images/engine.svg", 690, 820, 48, True, None, 4.8, 115, False, False, False, 6, "bajaj", "bajaj-pulsar-ns200", 2024, {"Links": "114L", "Type": "Silent Bush"}),
    ("MP-KTM-104", "Intake & Exhaust Valve Set (4-Piece Titanium-Nitride)", "Precision-ground intake and exhaust valves for high-RPM durability.", "ktm-powerparts", "engine-parts", "/images/engine.svg", 3290, 3800, 11, True, None, 4.9, 41, False, False, False, 12, "ktm", "ktm-rc-390", 2024, {"Valves": "2 Intake + 2 Exhaust"}),
    ("MP-REG-105", "OEM Cylinder Block & Piston Assembly (349cc)", "Factory-honed Nikasil-coated cylinder barrel with matched piston.", "re-genuine", "engine-parts", "/images/engine.svg", 6450, 7200, 9, True, None, 4.9, 53, False, False, False, 12, "royal-enfield", "re-hunter-350", 2024, {"Displacement": "349cc", "Coating": "Nikasil"}),
    ("MP-SKF-106", "Crankshaft Main Bearing & Oil Seal Kit", "High-speed C3 clearance crankshaft bearings for smooth engine revving.", "skf", "engine-parts", "/images/engine.svg", 1280, 1500, 27, True, None, 4.8, 68, False, False, False, 12, "yamaha", "yamaha-r15-v4", 2024, {"Clearance": "C3 High-Speed"}),
    ("MP-BMC-006", "BMC High-Flow Performance Air Filter (FM01097)", "Reusable oiled cotton gauze air filter increasing intake airflow by up to 18%.", "bmc", "air-filters", "/images/engine.svg", 4990, 5600, 11, False, "FM01097", 4.8, 64, True, True, False, 24, "royal-enfield", "re-himalayan-450", 2024, {"Material": "Oiled Cotton Gauze", "Washable": "Yes"}),
    ("MP-AMR-007", "Amaron Pro Bike Rider 12V 8Ah VRLA Battery (ETZ9-4)", "Factory-charged maintenance-free AGM battery with high cold cranking amps.", "amaron", "batteries", "/images/electrical.svg", 1850, 2200, 32, False, None, 4.6, 198, False, False, False, 48, "bajaj", "bajaj-dominar-400", 2024, {"Voltage": "12V", "Capacity": "8Ah", "Technology": "AGM VRLA"}),
    ("MP-APL-008", "Apollo Alpha H1 150/60 R17 Rear Radial Tyre", "W-rated steel-belted radial rear tyre for razor-sharp cornering.", "apollo", "tyres-wheels", "/images/chain.svg", 5490, 6200, 15, False, None, 4.8, 156, False, True, False, 36, "ktm", "ktm-rc-390", 2024, {"Size": "150/60 R17", "Type": "Tubeless Radial"}),
    ("MP-KTM-009", "KTM Genuine Slipper Clutch Assembly Kit", "Complete PASC slipper clutch hub, pressure plate, and friction plates.", "ktm-powerparts", "clutch-parts", "/images/engine.svg", 4650, 5200, 8, True, "JG551400", 4.9, 47, False, False, False, 6, "ktm", "ktm-duke-390", 2022, {"Type": "PASC Slipper", "Plates": "7 Friction + 6 Steel"}),
    ("MP-SKF-010", "SKF Tapered Roller Steering Cone Set", "Heavy-duty tapered roller bearings eliminating handlebar wobble.", "skf", "bearings", "/images/engine.svg", 890, 1050, 41, True, "SKF-32005X", 4.7, 93, False, False, False, 12, "royal-enfield", "re-interceptor-650", 2024, {"Type": "Tapered Roller", "Material": "Chrome Steel"}),
    ("MP-AKR-011", "Akrapovic Titanium Slip-On Exhaust Muffler", "EC/ECE type-approved titanium slip-on with carbon end cap.", "akrapovic", "exhaust-system", "/images/suspension.svg", 48500, 54000, 3, False, "S-K9SO7-ASZT", 5.0, 28, True, True, False, 24, "kawasaki", "kawasaki-z900", 2024, {"Material": "Grade-5 Titanium", "Weight Saving": "-2.1 kg"}),
    ("MP-BSH-012", "Bosch High-Pressure Fuel Injector (6-Hole)", "OEM 6-hole atomizing fuel injector for crisp cold starts.", "bosch", "fuel-system", "/images/electrical.svg", 2150, 2500, 17, True, "0280158233", 4.8, 52, False, False, False, 12, "tvs", "tvs-rr310", 2024, {"Flow Rate": "145 cc/min", "Nozzle": "6-Hole EV14"}),
]

EXTRA_TEMPLATES = [
    ("Brembo 320mm Floating Front Brake Rotor", "Stainless steel drilled floating disc for fade-free braking.", "brembo", "brake-parts", "/images/brake.svg", 8950, 10200, False, 4.9, 34, 12, "ktm", "ktm-duke-390", 2024, {"Diameter": "320mm", "Thickness": "5mm"}),
    ("Motul C2 Chain Lube Road (400ml)", "Colorless sticky chain lubricant for high-speed O-ring and X-ring chains.", "motul", "lubricants", "/images/chain.svg", 620, 699, False, 4.8, 420, 0, "yamaha", "yamaha-r15-v4", 2024, {"Volume": "400ml", "Type": "PTFE"}),
    ("Royal Enfield Genuine Touring Crash Guard", "Powder-coated tubular steel engine guard with sliders.", "re-genuine", "body-parts", "/images/suspension.svg", 3250, 3650, True, 4.7, 118, 12, "royal-enfield", "re-himalayan-450", 2024, {"Material": "25mm Mild Steel"}),
    ("KTM Genuine 43mm USD Fork Oil Seal Kit", "Low-friction WP Apex dual-lip fork oil and dust seal set.", "ktm-powerparts", "suspension", "/images/suspension.svg", 1120, 1300, True, 4.8, 77, 6, "ktm", "ktm-adv-390", 2024, {"Inner Diameter": "43mm"}),
    ("Bosch 7-Inch LED Projector Headlight Assembly", "E-marked 6000K high/low beam LED projector with halo DRL.", "bosch", "headlights", "/images/electrical.svg", 4290, 4990, False, 4.7, 89, 18, "royal-enfield", "re-classic-350", 2024, {"Output": "45W / 4200 Lumens"}),
    ("CNC Aluminum Bar-End Mirrors (Pair)", "Anti-glare blue-tinted convex mirrors milled from 6061-T6 billet.", "re-genuine", "riding-accessories", "/images/brake.svg", 2450, 2950, False, 4.6, 104, 12, "triumph", "triumph-speed-400", 2024, {"Material": "6061-T6 Aluminum"}),
    ("Rolon 428H Heavy Duty Chain Kit (132L)", "OEM replacement drive chain and sprocket set for 150-200cc bikes.", "rolon", "chain-sprocket", "/images/chain.svg", 1480, 1750, True, 4.5, 162, 6, "bajaj", "bajaj-pulsar-ns200", 2024, {"Pitch": "428H"}),
    ("Motul RBF 600 Dot 4 Racing Brake Fluid (500ml)", "High boiling point 312C synthetic racing brake fluid.", "motul", "lubricants", "/images/brake.svg", 980, 1150, False, 4.9, 84, 0, "kawasaki", "kawasaki-ninja-300", 2024, {"Dry Boiling": "312C"}),
    ("SKF 6202-2RSH Sealed Wheel Bearing (Pair)", "Double-lip rubber sealed deep groove ball bearings.", "skf", "bearings", "/images/engine.svg", 420, 520, True, 4.8, 130, 12, "honda", "honda-cb350", 2024, {"Bore": "15mm", "OD": "35mm"}),
    ("NGK Laser Iridium Spark Plug (LMAR8A-9)", "Twin-spark OEM grade iridium plug for modern BS6 engines.", "ngk", "electrical-parts", "/images/electrical.svg", 950, 1100, True, 4.8, 71, 12, "hero", "hero-xpulse-200", 2024, {"Thread": "10mm"}),
]


async def seed() -> None:
    async with get_db_context() as db:
        # 1. Users (Admin, Delivery, Customer)
        admin = (
            await db.execute(select(User).where(User.email_normalized == "admin@motoparts.com"))
        ).scalar_one_or_none()
        if admin is None:
            admin = User(
                email="admin@motoparts.com",
                password_hash=hash_password("Admin@1234"),
                role=UserRole.ADMIN,
                status=UserStatus.ACTIVE,
                email_verified=True,
                phone="+91 80000 00001",
                name="MotoParts Super Admin",
            )
            db.add(admin)

        delivery_user = (
            await db.execute(select(User).where(User.email_normalized == "delivery@motoparts.com"))
        ).scalar_one_or_none()
        if delivery_user is None:
            delivery_user = User(
                email="delivery@motoparts.com",
                password_hash=hash_password("Delivery@1234"),
                role=UserRole.DELIVERY,
                status=UserStatus.ACTIVE,
                email_verified=True,
                phone="+91 98765 43210",
                name="Vikram Delivery Partner",
            )
            db.add(delivery_user)
            await db.flush()
            db.add(
                DeliveryProfile(
                    user_id=delivery_user.id,
                    employee_id="DEL001",
                    phone="+91 98765 43210",
                    vehicle_type="motorcycle",
                    vehicle_number="KA01AB1234",
                    is_available=True,
                )
            )

        customer = (
            await db.execute(select(User).where(User.email_normalized == "aarav.sharma@example.in"))
        ).scalar_one_or_none()
        if customer is None:
            customer = User(
                email="aarav.sharma@example.in",
                role=UserRole.CUSTOMER,
                status=UserStatus.ACTIVE,
                email_verified=True,
                phone="+91 98100 12345",
                name="Aarav Sharma",
            )
            db.add(customer)
            await db.flush()
            db.add(CustomerProfile(user_id=customer.id, referral_code="MPAARAV1"))
            db.add(
                Address(
                    user_id=customer.id,
                    type=AddressType.HOME,
                    name="Aarav Sharma",
                    phone="+91 98100 12345",
                    address_line_1="42, 100 Feet Road, Indiranagar",
                    address_line_2="Near Metro Station",
                    city="Bengaluru",
                    state="Karnataka",
                    pincode="560038",
                    is_default=True,
                    is_serviceable=True,
                )
            )
            db.add(
                Address(
                    user_id=customer.id,
                    type=AddressType.WORK,
                    name="Aarav Sharma",
                    phone="+91 98100 12345",
                    address_line_1="Tower B, Embassy Tech Village, Outer Ring Road",
                    city="Bengaluru",
                    state="Karnataka",
                    pincode="560103",
                    is_default=False,
                    is_serviceable=True,
                )
            )

        # 2. Categories
        cat_map: dict[str, Category] = {}
        for idx, (slug, name, desc, img, icon) in enumerate(CATEGORIES_DATA):
            obj = (await db.execute(select(Category).where(Category.slug == slug))).scalar_one_or_none()
            if obj is None:
                obj = Category(
                    name=name, slug=slug, description=desc, image_url=img, icon=icon, display_order=idx
                )
                db.add(obj)
                await db.flush()
            cat_map[slug] = obj

        # 3. Part Brands
        brand_map: dict[str, Brand] = {}
        for idx, (slug, name, desc, is_oem) in enumerate(PART_BRANDS_DATA):
            obj = (await db.execute(select(Brand).where(Brand.slug == slug))).scalar_one_or_none()
            if obj is None:
                obj = Brand(
                    name=name,
                    slug=slug,
                    description=desc,
                    is_oem=is_oem,
                    logo_url="/images/engine.svg",
                    display_order=idx,
                )
                db.add(obj)
                await db.flush()
            brand_map[slug] = obj

        # 4. Bike Hierarchy
        bike_brand_map: dict[str, BikeBrand] = {}
        bike_model_map: dict[str, BikeModel] = {}
        bike_year_map: dict[tuple[str, int], BikeYear] = {}
        bike_variant_map: dict[tuple[str, int], BikeVariant] = {}

        for b_idx, (b_slug, b_name, models) in enumerate(BIKE_TREE_DATA):
            bb = (await db.execute(select(BikeBrand).where(BikeBrand.slug == b_slug))).scalar_one_or_none()
            if bb is None:
                bb = BikeBrand(name=b_name, slug=b_slug, display_order=b_idx)
                db.add(bb)
                await db.flush()
            bike_brand_map[b_slug] = bb

            for m_idx, (m_slug, m_name, years) in enumerate(models):
                bm = (
                    await db.execute(
                        select(BikeModel).where(
                            BikeModel.bike_brand_id == bb.id, BikeModel.slug == m_slug
                        )
                    )
                ).scalar_one_or_none()
                if bm is None:
                    bm = BikeModel(
                        bike_brand_id=bb.id, name=m_name, slug=m_slug, display_order=m_idx
                    )
                    db.add(bm)
                    await db.flush()
                bike_model_map[m_slug] = bm

                for y_num, variants in years:
                    by = (
                        await db.execute(
                            select(BikeYear).where(
                                BikeYear.bike_model_id == bm.id, BikeYear.year == y_num
                            )
                        )
                    ).scalar_one_or_none()
                    if by is None:
                        by = BikeYear(bike_model_id=bm.id, year=y_num)
                        db.add(by)
                        await db.flush()
                    bike_year_map[(m_slug, y_num)] = by

                    for v_idx, (v_name, v_eng, v_cc) in enumerate(variants):
                        v_slug = make_slug(v_name)
                        bv = (
                            await db.execute(
                                select(BikeVariant).where(
                                    BikeVariant.bike_year_id == by.id, BikeVariant.slug == v_slug
                                )
                            )
                        ).scalar_one_or_none()
                        if bv is None:
                            bv = BikeVariant(
                                bike_year_id=by.id,
                                name=v_name,
                                slug=v_slug,
                                engine=v_eng,
                                cc=v_cc,
                                fuel_type="petrol",
                                display_order=v_idx,
                            )
                            db.add(bv)
                            await db.flush()
                        if (m_slug, y_num) not in bike_variant_map:
                            bike_variant_map[(m_slug, y_num)] = bv

        # Customer garage default primary bike (KTM 390 Duke 2024)
        await db.flush()
        existing_garage = (
            await db.execute(
                select(func.count(CustomerBike.id)).where(CustomerBike.user_id == customer.id)
            )
        ).scalar_one()
        if existing_garage == 0:
            db.add(
                CustomerBike(
                    user_id=customer.id,
                    bike_brand_id=bike_brand_map["ktm"].id,
                    bike_model_id=bike_model_map["ktm-duke-390"].id,
                    bike_year_id=bike_year_map[("ktm-duke-390", 2024)].id,
                    bike_variant_id=bike_variant_map[("ktm-duke-390", 2024)].id,
                    is_primary=True,
                    nickname="Track Duke",
                )
            )

        # 5. Products (52 products)
        all_products = list(CORE_PRODUCTS)
        for i in range(34):
            tpl = EXTRA_TEMPLATES[i % len(EXTRA_TEMPLATES)]
            num = 13 + i
            name = f"{tpl[0]} (Series {i // 10 + 1})" if i >= 10 else tpl[0]
            sku = f"MP-{tpl[2][:3].upper()}-{num:03d}"
            price = tpl[5] + (i % 4) * 150
            orig = tpl[6] + (i % 4) * 180
            stock = max(5, (i * 7) % 45)
            all_products.append(
                (
                    sku,
                    name,
                    tpl[1],
                    tpl[2],
                    tpl[3],
                    tpl[4],
                    price,
                    orig,
                    stock,
                    tpl[7],
                    None,
                    tpl[8],
                    tpl[9],
                    i % 5 == 0,
                    i % 4 == 0,
                    i % 3 == 0,
                    tpl[10],
                    tpl[11],
                    tpl[12],
                    tpl[13],
                    tpl[14],
                )
            )

        for row in all_products:
            (
                sku, name, sdesc, brand_slug, cat_slug, img, price, orig_price, stock,
                is_oem, oem_num, rating, rev_cnt, is_new, is_feat, is_best,
                warranty, bb_slug, bm_slug, by_num, specs
            ) = row
            existing_p = (await db.execute(select(Product).where(Product.sku == sku))).scalar_one_or_none()
            if existing_p is not None:
                continue

            p = Product(
                sku=sku,
                name=name,
                slug=make_slug(f"{name}-{sku}", max_length=250),
                short_description=sdesc,
                description=f"{sdesc} Engineered to meet or exceed OEM tolerances. Tested for Indian road conditions.",
                brand_id=brand_map[brand_slug].id,
                category_id=cat_map[cat_slug].id,
                is_oem=is_oem,
                is_genuine_oem=is_oem,
                oem_part_number=oem_num,
                price=Decimal(str(price)),
                original_price=Decimal(str(orig_price)),
                cost_price=Decimal(str(round(price * 0.72, 2))),
                stock_quantity=stock,
                warranty_months=warranty,
                is_new=is_new,
                is_featured=is_feat,
                is_best_seller=is_best,
                rating=Decimal(str(rating)),
                review_count=rev_cnt,
                tags=[cat_map[cat_slug].name, brand_map[brand_slug].name, "OEM" if is_oem else "Performance"],
            )
            db.add(p)
            await db.flush()

            db.add(ProductImage(product_id=p.id, url=img, display_order=0, is_primary=True))
            for s_idx, (sk, sv) in enumerate(specs.items()):
                db.add(ProductSpecification(product_id=p.id, name=sk, value=sv, display_order=s_idx))

            db.add(
                ProductCompatibility(
                    product_id=p.id,
                    bike_brand_id=bike_brand_map[bb_slug].id,
                    bike_model_id=bike_model_map[bm_slug].id,
                    bike_year_id=bike_year_map[(bm_slug, by_num)].id,
                    bike_variant_id=bike_variant_map[(bm_slug, by_num)].id,
                    compatibility=CompatibilityStatus.CONFIRMED,
                )
            )
            db.add(Inventory(product_id=p.id, available_quantity=stock, reorder_point=10))

        # 6. Coupons
        now = datetime.now(timezone.utc)
        coupons_seed = [
            ("RIDE10", "10% off on orders above INR 1,499", CouponType.PERCENTAGE, Decimal("10"), Decimal("1499"), Decimal("500"), 1000),
            ("MOTO250", "Flat INR 250 off on orders above INR 2,499", CouponType.FIXED, Decimal("250"), Decimal("2499"), None, 500),
            ("TRACK15", "15% off on orders above INR 4,999", CouponType.PERCENTAGE, Decimal("15"), Decimal("4999"), Decimal("2000"), 200),
        ]
        for code, desc, ctype, val, min_ord, max_disc, ulim in coupons_seed:
            if (await db.execute(select(Coupon).where(Coupon.code == code))).scalar_one_or_none() is None:
                db.add(
                    Coupon(
                        code=code,
                        description=desc,
                        type=ctype,
                        value=val,
                        min_order_amount=min_ord,
                        max_discount_amount=max_disc,
                        valid_from=now - timedelta(days=1),
                        valid_until=now + timedelta(days=365),
                        usage_limit=ulim,
                        per_user_limit=5,
                        is_active=True,
                    )
                )

        # 7. Warehouses & Suppliers
        warehouses_seed = [
            ("BLR-01", "Bengaluru Central Hub", "Bengaluru", "Karnataka", "560038", 78, 1420, "Raghavendra Rao", True),
            ("PUN-02", "Pune West Distribution", "Pune", "Maharashtra", "411001", 64, 980, "Snehal Patil", False),
            ("DEL-03", "Delhi NCR North Hub", "Gurugram", "Haryana", "122001", 82, 1150, "Harpreet Singh", False),
            ("CHN-04", "Chennai South Port Hub", "Chennai", "Tamil Nadu", "600001", 55, 760, "Murugan Nathan", False),
        ]
        for code, name, city, state, pin, cap, skus, mgr, is_def in warehouses_seed:
            if (await db.execute(select(Warehouse).where(Warehouse.code == code))).scalar_one_or_none() is None:
                db.add(
                    Warehouse(
                        code=code,
                        name=name,
                        address_line_1=f"{name} Industrial Logistics Park",
                        city=city,
                        state=state,
                        pincode=pin,
                        capacity_percent=cap,
                        total_skus=skus,
                        manager_name=mgr,
                        is_default=is_def,
                    )
                )

        suppliers_seed = [
            ("SUP-01", "Brembo India Distributors", "Marco Bellini", "orders@brembo-in.example", "Pune", ["Brake Parts"], 3, True),
            ("SUP-02", "Motul Lubricants West", "Rajesh Khanna", "supply@motulwest.example", "Mumbai", ["Lubricants"], 2, True),
            ("SUP-03", "LGB Rolon OEM Division", "Senthil Kumar", "oem@lgbrolon.example", "Coimbatore", ["Chain and Sprocket"], 4, True),
            ("SUP-04", "NGK Spark Plugs India", "Kenji Sato", "b2b@ngkindia.example", "Gurugram", ["Electrical Parts"], 3, True),
            ("SUP-05", "Royal Enfield Genuine Spares", "Karthik Subramanian", "spares@re-oem.example", "Chennai", ["Engine Parts"], 5, True),
            ("SUP-06", "Bajaj-KTM Genuine Parts Hub", "Amitabh Kulkarni", "parts@ktmbajaj.example", "Chakan", ["Clutch Parts", "Suspension"], 3, True),
            ("SUP-07", "BMC Performance Imports", "Vikram Sethi", "imports@bmc-in.example", "New Delhi", ["Air Filters"], 6, True),
            ("SUP-08", "Bosch Two-Wheeler Systems", "Suresh Menon", "tw@boschin.example", "Bengaluru", ["Fuel System", "Headlights"], 2, True),
            ("SUP-09", "Amara Raja Batteries", "Prakash Rao", "amaron@amararaja.example", "Tirupati", ["Batteries"], 3, True),
            ("SUP-10", "SKF Automotive Bearings", "Neha Deshpande", "auto@skfindia.example", "Pune", ["Bearings"], 4, False),
        ]
        for code, name, contact, email, city, cats, lead, active in suppliers_seed:
            if (await db.execute(select(Supplier).where(Supplier.code == code))).scalar_one_or_none() is None:
                db.add(
                    Supplier(
                        code=code,
                        name=name,
                        contact_person=contact,
                        email=email,
                        city=city,
                        categories=cats,
                        lead_time_days=lead,
                        is_active=active,
                    )
                )

        # 8. Shipping Zones, Postcodes, Banners, CMS, Tax, Store Settings
        if (await db.execute(select(func.count(ShippingZone.id)))).scalar_one() == 0:
            zone = ShippingZone(
                name="Pan-India Standard",
                description="All serviceable Indian PIN codes",
                states=["Karnataka", "Maharashtra", "Delhi", "Tamil Nadu", "Haryana"],
                pincodes=["560", "400", "411", "110", "600", "122"],
                base_shipping_cost=Decimal("99.00"),
                free_shipping_threshold=Decimal("1999.00"),
                express_shipping_cost=Decimal("149.00"),
                estimated_days_min=2,
                estimated_days_max=5,
                cod_available=True,
                is_active=True,
                priority=10,
            )
            db.add(zone)
            await db.flush()
            for pin, city, state in [
                ("560038", "Bengaluru", "Karnataka"),
                ("560103", "Bengaluru", "Karnataka"),
                ("400001", "Mumbai", "Maharashtra"),
                ("411001", "Pune", "Maharashtra"),
                ("110001", "New Delhi", "Delhi"),
                ("600001", "Chennai", "Tamil Nadu"),
            ]:
                db.add(
                    ServiceablePostcode(
                        pincode=pin,
                        city=city,
                        state=state,
                        shipping_zone_id=zone.id,
                        is_serviceable=True,
                        delivery_days_min=2,
                        delivery_days_max=4,
                        cod_available=True,
                    )
                )

        if (await db.execute(select(func.count(Banner.id)))).scalar_one() == 0:
            db.add(
                Banner(
                    title="Your Bike. Your Parts.",
                    subtitle="100% genuine OEM & race-grade motorcycle spares delivered fast.",
                    image_url="/images/engine.svg",
                    link_url="/shop",
                    link_text="Shop All Parts",
                    position=BannerPosition.HOME_HERO,
                    display_order=1,
                    is_active=True,
                )
            )
            db.add(
                Banner(
                    title="Track Day Brake Deals",
                    subtitle="Up to 15% off on Brembo sintered pads & rotors.",
                    image_url="/images/brake.svg",
                    link_url="/offers",
                    link_text="View Offers",
                    position=BannerPosition.CATEGORY_TOP,
                    display_order=2,
                    is_active=True,
                )
            )

        cms_seed = [
            ("about", "About MOTOPARTS", "MOTOPARTS is built for riders, workshops, and enthusiasts across India who demand genuine OEM spare parts and race-proven aftermarket upgrades without guesswork."),
            ("support", "Shipping & Returns Policy", "Free pan-India delivery on orders above INR 1,999. Unused parts in original packaging qualify for 10-day easy returns."),
            ("contact", "Contact Us", "Reach our mechanic and order support team at support@motoparts.example or submit an inquiry form."),
        ]
        for slug, title, body in cms_seed:
            if (await db.execute(select(CMSPage).where(CMSPage.slug == slug))).scalar_one_or_none() is None:
                db.add(CMSPage(slug=slug, title=title, content=body, is_published=True))

        if (await db.execute(select(func.count(TaxSetting.id)))).scalar_one() == 0:
            db.add(TaxSetting(name="GST 18%", rate=Decimal("18.00"), hsn_code="8714", is_default=True))

        settings_seed = [
            ("general", {"store_name": "MOTOPARTS India", "currency": "INR", "timezone": "Asia/Kolkata"}, True),
            ("shipping", {"free_shipping_threshold": 1999, "standard_cost": 99, "express_cost": 149}, True),
            ("features", {"guest_checkout": True, "wishlist": True, "reviews": True, "cod": True}, True),
        ]
        for key, val, is_pub in settings_seed:
            if (await db.execute(select(StoreSetting).where(StoreSetting.key == key))).scalar_one_or_none() is None:
                db.add(StoreSetting(key=key, value=val, is_public=is_pub))

    print("Database seeded successfully!")


if __name__ == "__main__":
    asyncio.run(seed())
