"""Curated catalog of Indian states and cities for the customer city picker.

The picker must always show every city, with or without a QuickCart store.
`CITIES` maps each state/UT to its coverable cities; `ALIASES` maps common
shorthands and spellings typed by users onto the canonical names.
"""

cities_by_state: dict[str, list[str]] = {
    "Andhra Pradesh": [
        "Visakhapatnam", "Vijayawada", "Guntur", "Tirupati", "Nellore",
        "Kurnool", "Rajahmundry", "Amaravati",
    ],
    "Arunachal Pradesh": ["Itanagar", "Tawang", "Naharlagun"],
    "Assam": ["Guwahati", "Silchar", "Dibrugarh", "Jorhat", "Tezpur"],
    "Bihar": ["Patna", "Gaya", "Bhagalpur", "Muzaffarpur", "Darbhanga"],
    "Chhattisgarh": ["Raipur", "Bhilai", "Bilaspur", "Korba"],
    "Delhi (NCT)": ["New Delhi", "Delhi", "Dwarka", "Saket"],
    "Goa": ["Panaji", "Margao", "Vasco da Gama", "Mapusa"],
    "Gujarat": [
        "Ahmedabad", "Surat", "Vadodara", "Rajkot", "Gandhinagar",
        "Bhavnagar", "Junagadh", "Jamnagar", "Anand", "Vapi",
    ],
    "Haryana": [
        "Gurugram", "Faridabad", "Panipat", "Ambala", "Hisar",
        "Karnal", "Sonipat",
    ],
    "Himachal Pradesh": ["Shimla", "Dharamshala", "Manali", "Solan", "Baddi"],
    "Jammu & Kashmir": ["Srinagar", "Jammu", "Anantnag", "Baramulla"],
    "Jharkhand": ["Ranchi", "Jamshedpur", "Dhanbad", "Bokaro", "Deoghar"],
    "Karnataka": [
        "Bengaluru", "Mysuru", "Mangaluru", "Hubballi", "Belagavi",
        "Davanagere", "Ballari", "Udupi",
    ],
    "Kerala": [
        "Kochi", "Thiruvananthapuram", "Kozhikode", "Thrissur",
        "Kannur", "Kollam", "Palakkad", "Kottayam",
    ],
    "Ladakh": ["Leh", "Kargil"],
    "Lakshadweep": ["Kavaratti"],
    "Madhya Pradesh": [
        "Indore", "Bhopal", "Jabalpur", "Gwalior", "Ujjain",
        "Sagar", "Dewas", "Satna",
    ],
    "Maharashtra": [
        "Mumbai", "Pune", "Nagpur", "Nashik", "Thane", "Navi Mumbai",
        "Aurangabad", "Solapur", "Kolhapur", "Amravati", "Sangli", "Jalgaon",
    ],
    "Manipur": ["Imphal"],
    "Meghalaya": ["Shillong"],
    "Mizoram": ["Aizawl"],
    "Nagaland": ["Kohima", "Dimapur"],
    "Odisha": ["Bhubaneswar", "Cuttack", "Rourkela", "Puri", "Sambalpur"],
    "Puducherry": ["Puducherry", "Karaikal"],
    "Punjab": ["Ludhiana", "Amritsar", "Jalandhar", "Patiala", "Mohali", "Bathinda"],
    "Rajasthan": [
        "Jaipur", "Jodhpur", "Udaipur", "Kota", "Ajmer",
        "Bikaner", "Bharatpur", "Alwar",
    ],
    "Sikkim": ["Gangtok"],
    "Tamil Nadu": [
        "Chennai", "Coimbatore", "Madurai", "Tiruchirappalli", "Salem",
        "Tirunelveli", "Erode", "Vellore", "Thanjavur", "Thoothukudi",
    ],
    "Telangana": ["Hyderabad", "Warangal", "Nizamabad", "Karimnagar", "Khammam"],
    "Tripura": ["Agartala"],
    "Uttar Pradesh": [
        "Lucknow", "Kanpur", "Agra", "Noida", "Ghaziabad", "Varanasi",
        "Prayagraj", "Meerut", "Bareilly", "Gorakhpur", "Aligarh",
        "Jhansi", "Mathura",
    ],
    "Uttarakhand": ["Dehradun", "Haridwar", "Rishikesh", "Nainital", "Haldwani", "Roorkee"],
    "Andaman & Nicobar Islands": ["Port Blair"],
    "Chandigarh": ["Chandigarh"],
    "Dadra & Nagar Haveli and Daman & Diu": ["Silvassa", "Daman"],
    "West Bengal": ["Kolkata", "Howrah", "Durgapur", "Asansol", "Siliguri", "Darjeeling"],
}

_alias_groups: dict[str, list[str]] = {
    "Bengaluru": ["bangalore", "bengaluru", "bengalooru", "blr"],
    "Mumbai": ["bombay", "mumbai", "bmb", "mum"],
    "Chennai": ["madras", "chen", "chenai"],
    "Kolkata": ["calcutta", "kolkatta", "cal", "kol"],
    "Kochi": ["cochin", "ernakulam", "cok"],
    "Thiruvananthapuram": ["trivandrum", "tvm"],
    "Mysuru": ["mysore", "mys"],
    "Hubballi": ["hubli", "dharwad"],
    "Belagavi": ["belgaum"],
    "Gurugram": ["gurgaon", "ggn"],
    "Hyderabad": ["hyd", "secunderabad"],
    "Visakhapatnam": ["vizag", "vskp"],
    "Vijayawada": ["bezawada", "vja"],
    "Tirupati": ["tirupathi"],
    "New Delhi": ["delhi", "ncr", "ndls"],
    "Navi Mumbai": ["vashi", "navi mumbai", "kharghar"],
    "Thane": ["thane", "thana"],
    "Pune": ["poona", "pnq"],
    "Vadodara": ["baroda"],
    "Prayagraj": ["allahabad"],
    "Varanasi": ["banaras", "benaras", "kashi"],
    "Haridwar": ["hardwar"],
    "Puducherry": ["pondicherry", "pondy"],
    "Kozhikode": ["calicut"],
    "Kannur": ["cannanore"],
    "Kollam": ["quilon"],
    "Guwahati": ["gauhati", "ghy"],
    "Warangal": ["warangal urban"],
}

ALIASES: dict[str, list[str]] = {
    canon: [a for a in (groups or []) if a and a != canon.lower()]
    for canon, groups in _alias_groups.items()
    if canon in {c for cities in cities_by_state.values() for c in cities}
}

_CITY_STATE: dict[str, str] = {
    city: state
    for state, names in cities_by_state.items()
    for city in names
}


def city_state(city: str) -> str:
    """State for a canonical city name, or '' when the city is not catalogued."""
    return _CITY_STATE.get(city, "")


def resolve(city: str) -> tuple[str, str]:
    """Match a free-typed city to the catalog. Returns (canonical_or_raw, state).

    Handles case, extra spaces, common spellings and the alias table. Unknown
    cities come back unchanged with an empty state so they still appear in the
    network (honest data beats dropping branches).
    """
    raw = (city or "").strip()
    if not raw:
        return "", ""
    low = " ".join(raw.lower().split())
    for canonical, state in _CITY_STATE.items():
        if low == canonical.lower():
            return canonical, state
    for canonical, aliases in ALIASES.items():
        if low in aliases:
            return canonical, city_state(canonical)
    return raw, ""


def catalog_pairs() -> list[dict]:
    """Flat [{city, state}] list for type-ahead pickers."""
    out = []
    for state, names in cities_by_state.items():
        out.extend({"city": city, "state": state} for city in names)
    out.sort(key=lambda p: (p["state"], p["city"]))
    return out
