#!/usr/bin/env python3
"""
Automatically update Zelmiqo-R36S-Meta-Ads-Tracker.xlsx from either:
  1) A Meta Ads Manager CSV export (--csv path/to/export.csv)
  2) Live Meta Graph API v21.0 (--fetch-api with META_ACCESS_TOKEN & META_AD_ACCOUNT_ID)

Preserves all existing Excel formatting, colors, freeze panes, and formulas.
"""

import argparse
import csv
import datetime
import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from typing import Optional

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
ET.register_namespace("", NS)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_XLSX = os.path.join(BASE_DIR, "KSA-R36S-Meta-Ads-Tracker.xlsx")
DEFAULT_ENV_FILE = os.path.expanduser("~/.gemini/config/meta_ads.env")
START_DATE = datetime.date(2026, 12, 23)


def load_private_env(env_path: str = DEFAULT_ENV_FILE) -> None:
    """Load META_ACCESS_TOKEN and META_AD_ACCOUNT_ID from ~/.gemini/config/meta_ads.env if present."""
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v


def excel_date(dt: datetime.date) -> int:
    return (dt - datetime.date(1899, 12, 30)).days


def parse_date(s: str) -> Optional[datetime.date]:
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def parse_num(v) -> float:
    if v is None:
        return 0.0
    s = str(v).strip().replace(",", "").replace("₹", "").replace("SAR", "").strip()
    if not s or s == "-":
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def get_cell_num(root: ET.Element, cell_ref: str) -> float:
    """Read numeric value from an existing cell in worksheet XML."""
    for c in root.findall(f".//{{{NS}}}sheetData/{{{NS}}}row/{{{NS}}}c"):
        if c.attrib.get("r") == cell_ref:
            v_el = c.find(f"{{{NS}}}v")
            if v_el is not None and v_el.text is not None:
                return parse_num(v_el.text)
            t_el = c.find(f"{{{NS}}}is/{{{NS}}}t")
            if t_el is not None and t_el.text is not None:
                return parse_num(t_el.text)
            return 0.0
    return 0.0


def set_cell_value(root: ET.Element, cell_ref: str, value) -> None:
    """Update an existing cell's value while keeping its style attribute intact."""
    for c in root.findall(f".//{{{NS}}}sheetData/{{{NS}}}row/{{{NS}}}c"):
        if c.attrib.get("r") == cell_ref:
            for child in list(c):
                c.remove(child)
            c.attrib.pop("t", None)
            if value is None or value == "":
                return
            if isinstance(value, (int, float)):
                v_el = ET.SubElement(c, f"{{{NS}}}v")
                v_el.text = str(value)
            else:
                c.attrib["t"] = "inlineStr"
                is_el = ET.SubElement(c, f"{{{NS}}}is")
                t_el = ET.SubElement(is_el, f"{{{NS}}}t")
                t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                t_el.text = str(value)
            return


def pick_col(row: dict, candidates: list[str]) -> str:
    lower_map = {k.strip().lower(): k for k in row.keys() if k}
    for cand in candidates:
        if cand.lower() in lower_map:
            return row[lower_map[cand.lower()]]
    return ""


def load_csv_records(csv_path: str, xlsx_path: Optional[str] = None) -> dict:
    """
    Parse Meta Ads Manager exported CSV into:
      - daily_campaign[day_idx]
      - daily_adset[day_idx]
      - daily_ads[(day_idx, ad_name)]

    Supports both:
      1) Per-day exports ("Day" column or Reporting starts == Reporting ends)
      2) Cumulative campaign summary exports (no "Day" column, Reporting ends in campaign window)
    """
    daily_campaign: dict[int, dict] = {}
    daily_adset: dict[int, dict] = {}
    daily_ads: dict[tuple[int, str], dict] = {}
    cumulative_rows: list[tuple[int, dict, str, str]] = []

    with open(csv_path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            campaign_name = pick_col(row, ["Campaign name", "Campaign"]).strip()
            if campaign_name and "r36s" not in campaign_name.lower():
                continue

            day_col = pick_col(row, ["Day", "Date"])
            start_dt = parse_date(day_col or pick_col(row, ["Reporting starts"]))
            end_dt = parse_date(pick_col(row, ["Reporting ends"]))

            ad_name = pick_col(row, ["Ad name", "Ad"]).strip()
            adset_name = pick_col(row, ["Ad set name", "Ad Set"]).strip()

            metrics = {
                "spend": parse_num(pick_col(row, ["Amount spent (INR)", "Amount spent", "Spend (INR)", "Spend"])),
                "impr": int(parse_num(pick_col(row, ["Impressions"]))),
                "reach": int(parse_num(pick_col(row, ["Reach"]))),
                "clicks": int(parse_num(pick_col(row, ["Link clicks", "Clicks (all)"]))),
                "lpv": int(parse_num(pick_col(row, ["Landing page views", "Website landing page views"]))),
                "atc": int(parse_num(pick_col(row, ["Adds to cart", "Add to Cart", "Website adds to cart"]))),
                "ic": int(parse_num(pick_col(row, ["Checkouts initiated", "Initiate Checkout", "Website checkouts initiated"]))),
                "purchases": int(parse_num(pick_col(row, ["Purchases", "Website purchases", "Results"]))),
                "value": parse_num(pick_col(row, ["Purchases conversion value", "Website purchase conversion value", "Purchase Value (SAR)"])),
            }

            is_single_day = bool(day_col) or (start_dt is not None and (end_dt is None or start_dt == end_dt))
            if is_single_day and start_dt:
                day_idx = (start_dt - START_DATE).days + 1
                if not (1 <= day_idx <= 14):
                    continue
                if ad_name:
                    daily_ads[(day_idx, ad_name)] = metrics
                    for target in (daily_campaign, daily_adset):
                        cur = target.setdefault(day_idx, {k: 0 for k in metrics})
                        for k, v in metrics.items():
                            cur[k] += v
                elif adset_name:
                    daily_adset[day_idx] = metrics
                    cur = daily_campaign.setdefault(day_idx, {k: 0 for k in metrics})
                    for k, v in metrics.items():
                        cur[k] += v
                else:
                    daily_campaign[day_idx] = metrics
                    daily_adset[day_idx] = metrics
            elif end_dt:
                end_idx = (end_dt - START_DATE).days + 1
                if 1 <= end_idx <= 14:
                    cumulative_rows.append((end_idx, metrics, adset_name, ad_name))

    if not daily_campaign and cumulative_rows and xlsx_path and os.path.exists(xlsx_path):
        with zipfile.ZipFile(xlsx_path, "r") as zin:
            s2 = ET.fromstring(zin.read("xl/worksheets/sheet2.xml"))
        for end_idx, tot, adset_name, ad_name in cumulative_rows:
            prior = {k: 0.0 for k in tot}
            col_map = {
                "spend": "E",
                "impr": "F",
                "reach": "G",
                "clicks": "I",
                "lpv": "L",
                "atc": "M",
                "ic": "N",
                "purchases": "O",
                "value": "P",
            }
            for prev_day in range(1, end_idx):
                r = 4 + prev_day
                for metric, col in col_map.items():
                    prior[metric] += get_cell_num(s2, f"{col}{r}")

            delta = {
                "spend": max(0.0, round(tot["spend"] - prior["spend"], 2)),
                "impr": max(0, int(tot["impr"] - prior["impr"])),
                "reach": max(0, int(tot["reach"] - prior["reach"])),
                "clicks": max(0, int(tot["clicks"] - prior["clicks"])),
                "lpv": max(0, int(tot["lpv"] - prior["lpv"])),
                "atc": max(0, int(tot["atc"] - prior["atc"])),
                "ic": max(0, int(tot["ic"] - prior["ic"])),
                "purchases": max(0, int(tot["purchases"] - prior["purchases"])),
                "value": max(0.0, round(tot["value"] - prior["value"], 2)),
            }
            daily_campaign[end_idx] = delta
            daily_adset[end_idx] = delta
            if ad_name:
                daily_ads[(end_idx, ad_name)] = delta

    return {"campaign": daily_campaign, "adset": daily_adset, "ads": daily_ads}


def extract_action(actions: list, action_types: tuple[str, ...]) -> float:
    for item in actions or []:
        if item.get("action_type") in action_types:
            return parse_num(item.get("value"))
    return 0.0


def fetch_meta_api_records(token: str, ad_account_id: str) -> dict:
    """Pull daily insights for KSA | R36S | Sales | Purchase via Meta Graph API v21.0."""
    acct = ad_account_id if ad_account_id.startswith("act_") else f"act_{ad_account_id}"
    fields = "campaign_name,adset_name,ad_name,spend,impressions,reach,inline_link_clicks,actions,action_values"
    filtering = json.dumps([{"field": "campaign.name", "operator": "CONTAIN", "value": "R36S"}])
    time_range = json.dumps({"since": "2026-12-23", "until": "2027-01-05"})

    def query(level: str) -> list[dict]:
        params = urllib.parse.urlencode({
            "access_token": token,
            "level": level,
            "time_increment": 1,
            "time_range": time_range,
            "filtering": filtering,
            "fields": fields,
            "limit": 200,
        })
        url = f"https://graph.facebook.com/v21.0/{acct}/insights?{params}"
        with urllib.request.urlopen(url, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8")).get("data", [])

    def parse_row(item: dict) -> dict:
        actions = item.get("actions", [])
        values = item.get("action_values", [])
        return {
            "spend": parse_num(item.get("spend")),
            "impr": int(parse_num(item.get("impressions"))),
            "reach": int(parse_num(item.get("reach"))),
            "clicks": int(parse_num(item.get("inline_link_clicks"))),
            "lpv": int(extract_action(actions, ("landing_page_view",))),
            "atc": int(extract_action(actions, ("offsite_conversion.fb_pixel_add_to_cart", "add_to_cart"))),
            "ic": int(extract_action(actions, ("offsite_conversion.fb_pixel_initiate_checkout", "initiate_checkout"))),
            "purchases": int(extract_action(actions, ("offsite_conversion.fb_pixel_purchase", "purchase"))),
            "value": extract_action(values, ("offsite_conversion.fb_pixel_purchase", "purchase")),
        }

    daily_campaign, daily_adset, daily_ads = {}, {}, {}
    for item in query("campaign"):
        dt = parse_date(item.get("date_start"))
        if dt and 1 <= (dt - START_DATE).days + 1 <= 14:
            daily_campaign[(dt - START_DATE).days + 1] = parse_row(item)
    for item in query("adset"):
        dt = parse_date(item.get("date_start"))
        if dt and 1 <= (dt - START_DATE).days + 1 <= 14:
            daily_adset[(dt - START_DATE).days + 1] = parse_row(item)
    for item in query("ad"):
        dt = parse_date(item.get("date_start"))
        ad_name = (item.get("ad_name") or "").strip()
        if dt and ad_name and 1 <= (dt - START_DATE).days + 1 <= 14:
            daily_ads[((dt - START_DATE).days + 1, ad_name)] = parse_row(item)

    return {"campaign": daily_campaign, "adset": daily_adset, "ads": daily_ads}


def update_xlsx(xlsx_path: str, data: dict) -> None:
    tmp_path = xlsx_path + ".tmp"
    with zipfile.ZipFile(xlsx_path, "r") as zin:
        contents = {name: zin.read(name) for name in zin.namelist()}

    # Sheet 2 = Daily Campaign Tracking, Sheet 3 = Ad Set Tracking, Sheet 4 = Ads Tracking
    s2 = ET.fromstring(contents["xl/worksheets/sheet2.xml"])
    for day_idx, m in data["campaign"].items():
        r = 4 + day_idx
        set_cell_value(s2, f"E{r}", round(m["spend"], 2))
        set_cell_value(s2, f"F{r}", m["impr"])
        set_cell_value(s2, f"G{r}", m["reach"])
        set_cell_value(s2, f"I{r}", m["clicks"])
        set_cell_value(s2, f"L{r}", m["lpv"])
        set_cell_value(s2, f"M{r}", m["atc"])
        set_cell_value(s2, f"N{r}", m["ic"])
        set_cell_value(s2, f"O{r}", m["purchases"])
        set_cell_value(s2, f"P{r}", round(m["value"], 2))
    contents["xl/worksheets/sheet2.xml"] = ET.tostring(s2, encoding="utf-8", xml_declaration=True)

    s3 = ET.fromstring(contents["xl/worksheets/sheet3.xml"])
    for day_idx, m in data["adset"].items():
        r = 4 + day_idx
        set_cell_value(s3, f"F{r}", round(m["spend"], 2))
        set_cell_value(s3, f"G{r}", m["impr"])
        set_cell_value(s3, f"H{r}", m["reach"])
        set_cell_value(s3, f"J{r}", m["clicks"])
        set_cell_value(s3, f"M{r}", m["lpv"])
        set_cell_value(s3, f"N{r}", m["atc"])
        set_cell_value(s3, f"O{r}", m["ic"])
        set_cell_value(s3, f"P{r}", m["purchases"])
        set_cell_value(s3, f"Q{r}", round(m["value"], 2))
    contents["xl/worksheets/sheet3.xml"] = ET.tostring(s3, encoding="utf-8", xml_declaration=True)

    s4 = ET.fromstring(contents["xl/worksheets/sheet4.xml"])
    for (day_idx, ad_name), m in data["ads"].items():
        if "demo" in ad_name.lower():
            r = 5 + (day_idx - 1) * 2
        elif "gta" in ad_name.lower() or "unboxing" in ad_name.lower():
            r = 5 + (day_idx - 1) * 2 + 1
        else:
            continue
        set_cell_value(s4, f"G{r}", round(m["spend"], 2))
        set_cell_value(s4, f"H{r}", m["impr"])
        set_cell_value(s4, f"I{r}", m["reach"])
        set_cell_value(s4, f"K{r}", m["clicks"])
        set_cell_value(s4, f"N{r}", m["lpv"])
        set_cell_value(s4, f"O{r}", m["atc"])
        set_cell_value(s4, f"P{r}", m["ic"])
        set_cell_value(s4, f"Q{r}", m["purchases"])
        set_cell_value(s4, f"R{r}", round(m["value"], 2))
    contents["xl/worksheets/sheet4.xml"] = ET.tostring(s4, encoding="utf-8", xml_declaration=True)

    with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for name, payload in contents.items():
            zout.writestr(name, payload)
    os.replace(tmp_path, xlsx_path)


def main():
    parser = argparse.ArgumentParser(description="Auto-update Zelmiqo R36S Meta Ads Excel Tracker")
    parser.add_argument("--csv", help="Path to exported Meta Ads Manager CSV")
    parser.add_argument("--fetch-api", action="store_true", help="Pull live data from Meta Graph API")
    parser.add_argument("--xlsx", default=DEFAULT_XLSX, help="Target .xlsx path")
    args = parser.parse_args()

    if args.csv:
        records = load_csv_records(args.csv, args.xlsx)
    elif args.fetch_api:
        load_private_env()
        token = os.environ.get("META_ACCESS_TOKEN", "").strip()
        acct = os.environ.get("META_AD_ACCOUNT_ID", "").strip()
        if not token or not acct:
            raise SystemExit(
                "Missing Meta credentials. Save META_ACCESS_TOKEN and META_AD_ACCOUNT_ID in ~/.gemini/config/meta_ads.env"
            )
        records = fetch_meta_api_records(token, acct)
    else:
        raise SystemExit("Specify either --csv <file.csv> or --fetch-api")

    update_xlsx(args.xlsx, records)
    print(f"Updated {args.xlsx}: {len(records['campaign'])} campaign days, {len(records['ads'])} ad rows.")


if __name__ == "__main__":
    main()
