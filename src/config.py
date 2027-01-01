"""Every sector, type, colour and source is defined once, here."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"

BOROUGHS = ["Bronx", "Brooklyn", "Manhattan", "Queens", "Staten Island"]
COUNTIES = ("Bronx", "Kings", "New York", "Queens", "Richmond")
NEARBY = ("Nassau", "Westchester")  # counted for distance only, so the city's edge is not a wall
NEARBY_MILES = 3
OUTSIDE = "Outside NYC"
FT_PER_MILE = 5280
CRS_FT = 2263  # NY State Plane, feet

# One colour per sector; `ramp` runs near -> far for map shading.
SECTORS = {
    "Healthcare": {
        "color": "#257de0",
        "ramp": ["#e3effd", "#b6d5f8", "#6aabf1", "#2370cd", "#0e3d7e"],
        "types": ["Hospitals", "Primary care clinics", "Community health centers", "Urgent care",
                  "Dentists", "Optometrists", "Ophthalmologists", "Pharmacies",
                  "Mental health clinics", "Nursing homes"],
    },
    "Transportation": {
        "color": "#f47230",
        "ramp": ["#fdebe1", "#fbc9ae", "#f79a68", "#c24c12", "#7f2f0a"],
        "types": ["Subway stations", "Step-free subway stations", "Bus stops", "Frequent bus stops",
                  "Commuter rail", "Ferry landings", "Bike share"],
    },
    "Education": {
        "color": "#00b894",
        "ramp": ["#dcf6f0", "#a6e6d7", "#4fc9b0", "#087d65", "#064c3e"],
        "types": ["Child care", "Pre-K", "Elementary schools", "Middle schools", "High schools",
                  "Special education", "Colleges & universities", "Trade & business schools"],
    },
    "Food": {
        "color": "#f2a600",
        "ramp": ["#fdf3d9", "#f9dc97", "#eeb93a", "#996600", "#5c3e00"],
        "types": ["Supermarkets", "Small groceries", "Farmers markets", "Food pantries & kitchens", "Restaurants"],
    },
    "Safety": {
        "color": "#ee7fac",
        "ramp": ["#fdeaf2", "#f9c6da", "#ee8fb5", "#b8336c", "#651537"],
        "types": ["Police stations", "Firehouses", "Ambulance stations"],
    },
    "Community": {
        "color": "#6a4ce2",
        "ramp": ["#eeeafd", "#cfc5f8", "#a190ee", "#5a3fc6", "#2f1d78"],
        "types": ["Libraries", "Parks", "Playgrounds", "Community gardens", "Senior centers", "Community centers",
                  "Museums", "Public restrooms", "Banks"],
    },
}
TYPE_SECTOR = {t: s for s, v in SECTORS.items() for t in v["types"]}

# Ways to travel. Bands are minutes, the same for every type, so maps can be compared.
WALK_MPH = 3  # an average adult
STARTS_PER_TRACT = 5  # real addresses each tract is measured from
TRAVEL = {"Walk": {"column": "walk", "edges": [5, 10, 20, 40], "labels": ["Under 5 min", "5–10", "10–20", "20–40", "Over 40"], "good": 10},
          "Subway & bus": {"column": "transit", "edges": [10, 20, 30, 45], "labels": ["Under 10 min", "10–20", "20–30", "30–45", "Over 45"], "good": 20}}
SCHOOLS = ("Elementary schools", "Middle schools", "High schools")  # can be filtered by who runs them

FREQUENT_BUSES_PER_HOUR = 6  # a bus every 10 minutes or better, weekdays 7am-7pm

# National provider registry: search term -> (type, accepted taxonomy code prefixes)
NPI = {
    "Dentist": ("Dentists", ("1223",)),
    "Optometrist": ("Optometrists", ("152W",)),
    "Ophthalmology": ("Ophthalmologists", ("207W",)),
    "Urgent Care": ("Urgent care", ("261QU0200X",)),
}

# Census ACS 2020-2024 tables, and CDC PLACES 2025 measures, used to describe each area
ACS_TABLES = ["B01003", "B09001", "B09020", "B19013", "C17002", "B08201", "B25064", "B15003", "B22010", "B28002", "C16002", "B19001", "B25063"]
# Lower edges of the income and rent brackets, for working out true medians of combined areas
BRACKETS = {"income": ("B19001", 2, [0, 10, 15, 20, 25, 30, 35, 40, 45, 50, 60, 75, 100, 125, 150, 200], 1000),
            "rent": ("B25063", 3, [0, 100, 150, 200, 250, 300, 350, 400, 450, 500, 550, 600, 650, 700, 750, 800, 900, 1000,
                                   1250, 1500, 2000, 2500, 3000, 3500], 1)}
CDC = ["GHLTH", "DIABETES", "CASTHMA", "OBESITY", "BPHIGH", "MHLTH", "ACCESS2", "DENTAL", "VISION", "MOBILITY",
       "DISABILITY", "FOODINSECU", "LACKTRPT"]

# Everything known about an area. key: (group, label, format, weight used when averaging tracts)
MEASURES = {
    "population": ("People", "Population", "{:,.0f}", None),
    "density": ("People", "People per square mile", "{:,.0f}", None),
    "under18": ("People", "Under 18", "{:.0f}%", "population"),
    "over65": ("People", "Age 65 and over", "{:.0f}%", "population"),
    "limited_english": ("People", "Households with limited English", "{:.0f}%", "households"),
    "income": ("Money & home", "Median household income", "${:,.0f}", "households"),
    "poverty": ("Money & home", "In poverty", "{:.0f}%", "population"),
    "food_stamps": ("Money & home", "Households on food stamps", "{:.0f}%", "households"),
    "no_degree": ("Money & home", "Adults without a college degree", "{:.0f}%", "population"),
    "rent": ("Money & home", "Median rent", "${:,.0f}", "households"),
    "no_car": ("Money & home", "Households without a car", "{:.0f}%", "households"),
    "no_internet": ("Money & home", "Homes without internet", "{:.0f}%", "households"),
    "uninsured": ("Health", "Adults without insurance", "{:.0f}%", "population"),
    "poor_health": ("Health", "Fair or poor health", "{:.0f}%", "population"),
    "diabetes": ("Health", "Diabetes", "{:.0f}%", "population"),
    "asthma": ("Health", "Asthma", "{:.0f}%", "population"),
    "obesity": ("Health", "Obesity", "{:.0f}%", "population"),
    "blood_pressure": ("Health", "High blood pressure", "{:.0f}%", "population"),
    "mental_distress": ("Health", "Frequent mental distress", "{:.0f}%", "population"),
    "no_dentist": ("Health", "No dental visit in a year", "{:.0f}%", "population"),
    "vision": ("Health", "Vision disability", "{:.0f}%", "population"),
    "mobility": ("Health", "Trouble walking", "{:.0f}%", "population"),
    "food_insecure": ("Health", "Food insecurity", "{:.0f}%", "population"),
    "crash_rate": ("Safety & housing", "Injury crashes per square mile", "{:,.0f}", None),
    "violent_rate": ("Safety & housing", "Violent crimes per 1,000 residents", "{:,.1f}", None),
    "felony_rate": ("Safety & housing", "Felonies per 1,000 residents", "{:,.0f}", None),
    "eviction_rate": ("Safety & housing", "Evictions per 1,000 households", "{:,.1f}", None),
    "heat_rate": ("Safety & housing", "No-heat complaints per 1,000 residents", "{:,.0f}", None),
    "rodent_rate": ("Safety & housing", "Rodent complaints per 1,000 residents", "{:,.0f}", None),
    "noise_rate": ("Safety & housing", "Noise complaints per 1,000 residents", "{:,.0f}", None),
}
CDC_NAMES = {"GHLTH": "poor_health", "DIABETES": "diabetes", "CASTHMA": "asthma", "OBESITY": "obesity",
             "BPHIGH": "blood_pressure", "MHLTH": "mental_distress", "ACCESS2": "uninsured", "DENTAL": "no_dentist",
             "VISION": "vision", "MOBILITY": "mobility", "FOODINSECU": "food_insecure"}

# Plain name -> police levels and offense names it covers
CRIMES = {
    "Murder": (["FELONY"], ["MURDER & NON-NEGL. MANSLAUGHTER"]),
    "Robbery": (["FELONY"], ["ROBBERY"]),
    "Serious assault": (["FELONY"], ["FELONY ASSAULT"]),
    "Burglary": (["FELONY"], ["BURGLARY"]),
    "Grand theft": (["FELONY"], ["GRAND LARCENY"]),
    "Car theft": (["FELONY"], ["GRAND LARCENY OF MOTOR VEHICLE"]),
    "Petty theft": (["MISDEMEANOR"], ["PETIT LARCENY"]),
    "Minor assault": (["MISDEMEANOR"], ["ASSAULT 3 & RELATED OFFENSES"]),
    "Vandalism": (["FELONY", "MISDEMEANOR"], ["CRIMINAL MISCHIEF & RELATED OF"]),
    "Drugs": (["FELONY", "MISDEMEANOR"], ["DANGEROUS DRUGS"]),
    "Weapons": (["FELONY", "MISDEMEANOR"], ["DANGEROUS WEAPONS"]),
}
MAJOR = ["Murder", "Robbery", "Serious assault", "Burglary", "Grand theft", "Car theft"]  # the NYPD's seven, without rape
VIOLENT = ["Murder", "Robbery", "Serious assault"]
CRIME_TYPES = ["All major crimes", "Murder", "Shootings", *MAJOR[1:], *[k for k in CRIMES if k not in MAJOR]]

# What makes a place type matter more in one area than another. Higher = more need.
NEED = {
    "Hospitals": ["poor_health", "over65", "no_car"],
    "Primary care clinics": ["uninsured", "poor_health", "poverty"],
    "Community health centers": ["uninsured", "poor_health", "poverty"],
    "Urgent care": ["uninsured", "under18", "poverty"],
    "Dentists": ["no_dentist", "poverty"],
    "Optometrists": ["vision", "over65"],
    "Ophthalmologists": ["vision", "over65"],
    "Pharmacies": ["over65", "blood_pressure", "no_car"],
    "Mental health clinics": ["mental_distress", "poverty"],
    "Nursing homes": ["over65", "mobility"],
    "Subway stations": ["no_car", "poverty", "density"],
    "Step-free subway stations": ["mobility", "over65", "no_car"],
    "Bus stops": ["no_car", "poverty", "mobility"],
    "Frequent bus stops": ["no_car", "poverty", "mobility"],
    "Commuter rail": ["no_car", "density"],
    "Ferry landings": ["no_car", "density"],
    "Bike share": ["no_car", "density"],
    "Child care": ["under5", "poverty"],
    "Pre-K": ["under5", "poverty"],
    "Elementary schools": ["age5_11", "poverty"],
    "Middle schools": ["age9_14", "poverty"],
    "High schools": ["age12_17", "poverty"],
    "Special education": ["under18", "poverty"],
    "Colleges & universities": ["no_degree", "poverty"],
    "Trade & business schools": ["no_degree", "poverty"],
    "Supermarkets": ["food_insecure", "no_car", "poverty"],
    "Small groceries": ["food_insecure", "no_car", "poverty"],
    "Farmers markets": ["food_insecure", "food_stamps"],
    "Food pantries & kitchens": ["food_insecure", "poverty"],
    "Restaurants": ["density"],
    "Police stations": ["felony_rate", "density"],
    "Firehouses": ["density", "over65"],
    "Ambulance stations": ["over65", "poor_health"],
    "Libraries": ["no_internet", "under18", "poverty"],
    "Parks": ["density", "under18", "poverty"],
    "Playgrounds": ["under18", "density"],
    "Community gardens": ["density", "poverty"],
    "Senior centers": ["over65", "poverty"],
    "Community centers": ["under18", "poverty"],
    "Museums": ["under18", "no_degree"],
    "Public restrooms": ["density", "over65"],
    "Banks": ["poverty", "no_internet"],
}
EXTRA_LABELS = {"under5": "Under 5", "age5_11": "Age 5 to 11", "age9_14": "Age 9 to 14", "age12_17": "Age 12 to 17"}
