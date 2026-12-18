DEFAULT_CHECKLIST = [
    "Verify the report (details, location, photo)",
    "Assign a team",
    "Visit the site and take action",
    "Record the action taken",
    "Close the request with an outcome",
]

# Added to every department's outcomes
COMMON_OUTCOMES = ["False report / invalid", "Handed over to another department"]

PLAYBOOKS = {
    "Fire": {
        "outcomes": ["Fire extinguished", "Rescue completed", "Hazard secured"],
        "checklists": {
            "fire": ["Confirm location and check the photo", "Dispatch nearest fire engine",
                     "Cut power / gas supply", "Evacuate people nearby", "Extinguish the fire",
                     "Search for trapped people", "Cooling and final safety inspection"],
            "accident": ["Dispatch rescue unit with cutting tools", "Check for fuel leak / fire risk",
                         "Extricate trapped people", "Hand over injured to Health", "Clear hazards from the road"],
            "building": ["Dispatch rescue unit and heavy equipment", "Cordon off the area",
                         "Search for trapped people", "Support unstable structure",
                         "Hand over to Municipality for structural inspection"],
            "default": ["Confirm location", "Dispatch rescue unit", "Secure the area",
                        "Rescue / assist people", "Final safety check"],
        },
    },
    "Police": {
        "outcomes": ["Situation controlled", "FIR / complaint registered", "Traffic restored"],
        "checklists": {
            "crime": ["Verify the report", "Dispatch nearest patrol", "Secure the scene",
                      "Collect statements and evidence", "Register FIR / NC if required", "Follow up with the citizen"],
            "accident": ["Dispatch traffic unit", "Divert and control traffic", "Secure the scene",
                         "Record the incident (panchnama)", "Clear the road"],
            "flood": ["Support evacuation", "Divert traffic from affected roads", "Crowd control at relief points"],
            "default": ["Verify the report", "Dispatch patrol", "Secure the area", "Control crowd / traffic", "Record action taken"],
        },
    },
    "Health": {
        "outcomes": ["Patient treated on site", "Patient shifted to hospital", "Medical camp set up"],
        "checklists": {
            "medical": ["Dispatch nearest ambulance", "Give first aid on site",
                        "Shift patient to nearest hospital", "Alert hospital for admission", "Record patient handover"],
            "accident": ["Dispatch ambulance(s)", "Triage injured people on site",
                         "Transfer critical patients to hospital", "Alert trauma / emergency ward", "Record handover"],
            "default": ["Dispatch medical team", "Set up first-aid point", "Treat / shift patients",
                        "Coordinate with hospitals", "Record handover"],
        },
    },
    "Forest": {
        "outcomes": ["Animal rescued and released", "Animal guided away", "Area secured and warning issued", "No animal found"],
        "checklists": {
            "default": ["Verify the sighting (photo / pug marks)", "Warn villagers and keep people away",
                        "Dispatch rapid rescue team", "Cordon the area and control the crowd",
                        "Capture / tranquilize / guide the animal away", "Release in a safe habitat",
                        "File damage / compensation report if needed"],
        },
    },
    "Municipality": {
        "outcomes": ["Repair completed", "Water supply restored", "Debris / waste cleared",
                     "Temporary fix done", "Scheduled for major work"],
        "checklists": {
            "road": ["Inspect the site", "Place barricades / warning signs", "Arrange material and crew",
                     "Repair the road", "Quality check"],
            "water": ["Locate the leak / burst", "Shut off the valve", "Arrange water tanker for residents",
                      "Repair the pipeline", "Restore and test supply", "Clean up the site"],
            "tree": ["Barricade the area", "Cut and clear the tree", "Remove debris"],
            "sanitation": ["Inspect the site", "Send sanitation crew", "Clear garbage / clean drain", "Disinfect if needed"],
            "building": ["Structural safety inspection", "Declare safe / unsafe", "Seal or demolish if unsafe"],
            "landslide": ["Inspect the road / site", "Clear debris with machinery", "Place warning signs", "Reopen the route"],
            "default": ["Inspect the site", "Arrange crew", "Carry out work", "Quality check"],
        },
    },
    "Electricity": {
        "outcomes": ["Supply restored", "Fault repaired", "Pole / wire replaced", "Scheduled for repair"],
        "checklists": {
            "electricity": ["Switch off supply to the affected line", "Barricade the area",
                            "Send line repair crew", "Repair / replace pole or wire",
                            "Restore supply", "Final safety check"],
            "streetlight": ["Inspect the light", "Replace bulb / fuse / cable", "Test the light"],
            "default": ["Inspect the fault", "Send repair crew", "Repair and test"],
        },
    },
    "Disaster Management": {
        "outcomes": ["Area evacuated", "Relief distributed", "Situation under control", "Damage assessment done"],
        "checklists": {
            "default": ["Assess the situation and set alert level", "Issue public warning",
                        "Evacuate people to shelters", "Deploy NDRF / relief teams",
                        "Distribute food, water and relief", "Coordinate with other departments",
                        "Complete damage assessment"],
        },
    },
}


def get_playbook(dept, category):
    pb = PLAYBOOKS.get(dept, {})
    lists = pb.get("checklists", {})
    steps = lists.get(category) or lists.get("default") or DEFAULT_CHECKLIST
    return steps, get_outcomes(dept)


def get_outcomes(dept):
    base = PLAYBOOKS.get(dept, {}).get("outcomes", ["Work completed"])
    return base + COMMON_OUTCOMES