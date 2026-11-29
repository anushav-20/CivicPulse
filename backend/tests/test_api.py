def csv_bytes(header: str, *lines: str) -> bytes:
    return ("\n".join([header, *lines]) + "\n").encode()


# ------------------------------------------------------------------ public access
def test_public_can_browse_without_login(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    geo = client.get("/api/districts/geojson", params={"metric": "population", "year": 2025}).json()
    assert geo["type"] == "FeatureCollection" and len(geo["features"]) == 18
    assert all(f["properties"]["value"] for f in geo["features"])
    assert client.get("/api/bills").json()["total"] > 0
    assert client.get("/api/auth/whoami").json() == {"authenticated": False, "role": "public"}


def test_invalid_token_is_rejected_not_downgraded(client):
    assert client.get("/api/bills", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_district_detail_and_comparison(client):
    feature = client.get("/api/districts/geojson").json()["features"][0]
    detail = client.get(f"/api/districts/{feature['id']}").json()
    assert detail["legislator"] and {"population", "transit_commute_share"} <= {s["metric"] for s in detail["statistics"]}

    ids = ",".join(str(f["id"]) for f in client.get("/api/districts/geojson").json()["features"][:3])
    table = client.get("/api/districts/compare/table", params={"district_ids": ids}).json()
    assert len({r["district_id"] for r in table}) == 3
    trend = client.get("/api/districts/compare/trend", params={"district_ids": ids, "metric": "ev_registrations"}).json()
    assert len(trend) == 3 * 10
    report = client.get("/api/reports/districts.csv", params={"district_ids": ids})
    assert report.status_code == 200 and report.text.startswith("code,name,category")
    assert client.get("/api/districts/compare/table", params={"district_ids": "1,2,3,4,5,6,7"}).status_code == 422


# ------------------------------------------------------------------ RLS: advanced tier
def test_advanced_data_hidden_from_public_and_researchers(client, researcher, analyst):
    did = client.get("/api/districts/geojson").json()["features"][0]["id"]
    public = {s["metric"] for s in client.get(f"/api/districts/{did}").json()["statistics"]}
    as_researcher = {s["metric"] for s in client.get(f"/api/districts/{did}", headers=researcher).json()["statistics"]}
    as_analyst = {s["metric"] for s in client.get(f"/api/districts/{did}", headers=analyst).json()["statistics"]}
    assert "energy_burden_pct" not in public and "energy_burden_pct" not in as_researcher
    assert "energy_burden_pct" in as_analyst

    # The downloadable report respects the same rules.
    assert "energy_burden_pct" not in client.get("/api/reports/districts.csv", params={"district_ids": did}).text
    assert client.get("/api/advanced/rankings", headers=researcher).status_code == 403
    assert len(client.get("/api/advanced/rankings", headers=analyst).json()) == 18


# ------------------------------------------------------------------ bills
def test_bill_search_filters_and_detail(client):
    all_bills = client.get("/api/bills", params={"limit": 100}).json()
    co = client.get("/api/bills", params={"state": "CO", "limit": 100}).json()
    assert 0 < co["total"] < all_bills["total"] and all(b["state"] == "CO" for b in co["results"])

    solar = client.get("/api/bills", params={"q": "solar"}).json()
    assert solar["total"] >= 1 and all("Solar" in b["title"] for b in solar["results"])

    signed = client.get("/api/bills", params={"status": "signed"}).json()["results"]
    bill = client.get(f"/api/bills/{signed[0]['id']}").json()
    assert bill["sponsors"] and [t["status"] for t in bill["timeline"]][-1] == "signed"
    assert bill["votes"] and bill["votes"][0]["records"]
    assert client.get("/api/bills/99999").status_code == 404


def test_compare_states(client):
    data = client.get("/api/bills/compare-states", params={"category": "clean_energy"}).json()
    assert {s["state"] for s in data["states"]} <= {"CO", "WY", "NM"} and data["states"]
    assert all(0 <= s["enactment_rate"] <= 1 for s in data["states"])


# ------------------------------------------------------------------ researcher workspace + isolation
def test_tracking_and_comparisons_are_private(client, researcher, researcher2):
    assert client.post("/api/bills/1/track").status_code == 401
    assert client.post("/api/bills/1/track", headers=researcher).status_code == 201
    assert [b["id"] for b in client.get("/api/me/tracked", headers=researcher).json()] == [1]
    assert client.get("/api/me/tracked", headers=researcher2).json() == []

    saved = client.post("/api/me/comparisons", json={"name": "Front Range", "district_ids": [1, 2], "metric": "pm25"},
                        headers=researcher)
    assert saved.status_code == 201
    assert client.get("/api/me/comparisons", headers=researcher2).json() == []
    # Another researcher cannot delete it: RLS makes the row invisible to them.
    assert client.delete(f"/api/me/comparisons/{saved.json()['id']}", headers=researcher2).status_code == 404


# ------------------------------------------------------------------ admin data management
def test_only_admin_can_import(client, analyst):
    files = {"file": ("s.csv", csv_bytes("district_code,year,category,metric,value,unit", "CO-HD-01,2025,energy,x,1,u"))}
    assert client.post("/api/admin/imports", data={"dataset_type": "district_stats"}, files=files, headers=analyst).status_code == 403


def test_import_validation_and_history(client, admin):
    bad = csv_bytes("district_code,year,category,metric,value,unit", "ZZ-HD-99,soon,weather,rain,lots,mm")
    resp = client.post("/api/admin/imports", data={"dataset_type": "district_stats"}, files={"file": ("bad.csv", bad)},
                       headers=admin)
    assert resp.status_code == 422
    err = resp.json()["detail"]["errors"][0]
    assert "unknown district" in err and "invalid year" in err and "invalid category" in err

    good = csv_bytes("district_code,year,category,metric,value,unit,tier",
                     "CO-HD-01,2025,energy,rooftop_solar_permits,321,permits,public",
                     "CO-HD-02,2025,energy,rooftop_solar_permits,198,permits,public")
    dry = client.post("/api/admin/imports", data={"dataset_type": "district_stats", "dry_run": "true"},
                      files={"file": ("g.csv", good)}, headers=admin).json()
    assert dry == {"dry_run": True, "valid_rows": 2, "errors": []}
    done = client.post("/api/admin/imports", data={"dataset_type": "district_stats"}, files={"file": ("g.csv", good)},
                       headers=admin)
    assert done.status_code == 201 and done.json()["rows_imported"] == 2
    geo = client.get("/api/districts/geojson", params={"metric": "rooftop_solar_permits", "year": 2025}).json()
    assert sorted(f["properties"]["value"] for f in geo["features"] if f["properties"]["value"]) == [198, 321]

    history = client.get("/api/admin/imports", headers=admin).json()
    assert history[0]["filename"] == "g.csv" and history[0]["rows_imported"] == 2


def test_bill_import_creates_update_for_trackers(client, admin, researcher):
    bill = client.get("/api/bills", params={"status": "in_committee", "limit": 1}).json()["results"][0]
    detail = client.get(f"/api/bills/{bill['id']}").json()
    client.post(f"/api/bills/{bill['id']}/track", headers=researcher)
    client.post(f"/api/me/tracked/{bill['id']}/seen", headers=researcher)

    row = ",".join([detail["state"], detail["number"], f'"{detail["title"]}"', "Updated summary", detail["category"],
                    "passed_chamber", str(detail["session_year"]), str(detail["introduced_on"])])
    resp = client.post("/api/admin/imports", data={"dataset_type": "bills"},
                       files={"file": ("bills.csv", csv_bytes("state,number,title,summary,category,status,session_year,introduced_on", row))},
                       headers=admin)
    assert resp.status_code == 201, resp.text
    tracked = {b["id"]: b for b in client.get("/api/me/tracked", headers=researcher).json()}
    assert tracked[bill["id"]]["new_updates"] == 1 and tracked[bill["id"]]["status"] == "passed_chamber"


def test_admin_user_management_and_audit(client, admin, researcher):
    assert client.get("/api/admin/users", headers=researcher).status_code == 403
    users = client.get("/api/admin/users", headers=admin).json()
    target = next(u for u in users if u["email"] == "researcher2@civicpulse.dev")
    assert client.patch(f"/api/admin/users/{target['id']}", json={"role": "analyst"}, headers=admin).status_code == 200
    me = next(u for u in users if u["email"] == "admin@civicpulse.dev")
    assert client.patch(f"/api/admin/users/{me['id']}", json={"active": False}, headers=admin).status_code == 400
    actions = {a["action"] for a in client.get("/api/admin/audit", headers=admin).json()}
    assert {"login", "import", "update_user"} <= actions


def test_deactivated_user_loses_access(client, admin):
    reg = client.post("/api/auth/register", json={"email": "temp@example.com", "password": "LongPassword1", "full_name": "Temp"})
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    me = client.get("/api/auth/me", headers=headers).json()
    assert me["role"] == "researcher"  # self-registration can never create an analyst or admin
    client.patch(f"/api/admin/users/{me['id']}", json={"active": False}, headers=admin)
    assert client.get("/api/me/tracked", headers=headers).status_code == 401
