"""Species names and elemental compositions."""

# Instrument species name -> rdfs:label in the catalysis-data-format ontology
PREF_NAMES = {
    "1-propanol": "n-C3H7OH",
    "Acetaldehyde": "CH3CHO",
    "Acetone": "CH3COCH3",
    "Ammonia": "NH3",
    "C2H4": "C2H4",
    "C2H6": "C2H6",
    "C3H6": "C3H6",
    "C3H8": "C3H8",
    "CH4": "CH4",
    "CO": "CO",
    "CO2": "CO2",
    "EtOH": "C2H5OH",
    "H2": "H2",
    "H2O": "H2O",
    "MeOH": "CH3OH",
    "N2": "N2",
    "N2O": "N2O",
    "O2": "O2",
    "Propionaldehyde": "C2H5CHO",
    "Formic acid": "HCOOH",  # TODO: not in the ontology
}

# Preferred name -> number of C, H, O and N atoms
COMPOSITION = {
    "n-C3H7OH": {"C": 3, "H": 8, "O": 1, "N": 0},
    "CH3CHO": {"C": 2, "H": 4, "O": 1, "N": 0},
    "CH3COCH3": {"C": 3, "H": 6, "O": 1, "N": 0},
    "NH3": {"C": 0, "H": 3, "O": 0, "N": 1},
    "C2H4": {"C": 2, "H": 4, "O": 0, "N": 0},
    "C2H6": {"C": 2, "H": 6, "O": 0, "N": 0},
    "C3H6": {"C": 3, "H": 6, "O": 0, "N": 0},
    "C3H8": {"C": 3, "H": 8, "O": 0, "N": 0},
    "CH4": {"C": 1, "H": 4, "O": 0, "N": 0},
    "CO": {"C": 1, "H": 0, "O": 1, "N": 0},
    "CO2": {"C": 1, "H": 0, "O": 2, "N": 0},
    "C2H5OH": {"C": 2, "H": 6, "O": 1, "N": 0},
    "H2": {"C": 0, "H": 2, "O": 0, "N": 0},
    "H2O": {"C": 0, "H": 2, "O": 1, "N": 0},
    "CH3OH": {"C": 1, "H": 4, "O": 1, "N": 0},
    "N2": {"C": 0, "H": 0, "O": 0, "N": 2},
    "N2O": {"C": 0, "H": 0, "O": 1, "N": 2},
    "O2": {"C": 0, "H": 0, "O": 2, "N": 0},
    "C2H5CHO": {"C": 3, "H": 6, "O": 1, "N": 0},
    "HCOOH": {"C": 1, "H": 2, "O": 2, "N": 0},
}

# Feed gas -> carbon oxidation state
FEEDS = {"CO2": 4, "CO": 2}
