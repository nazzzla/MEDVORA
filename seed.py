"""MEDVORA demo data generator.

Every number is produced by replaying 120 days of *real transactions* through the same service layer
the application uses (receipts, issues, transfers, POs, opname, returns), so opening balances,
history, batches, ledger and current stock are always consistent. Dates are relative to the day the
database is initialised, therefore expiry monitoring and dashboards stay relevant in demonstrations.

Run:  python seed.py            (or: flask --app app seed --force)
All names, hospital and suppliers are fictional. No patient data is used.
"""
import os
import sys

try:  # same behaviour as app.py: load .env BEFORE config/environment is resolved
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover
    pass

import math
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from inventory import create_app
from inventory.extensions import db
from inventory.models import (Batch, Category, Department, InventoryRequest, InventoryRequestDetail, Item, PurchaseOrder,
                              PurchaseOrderDetail, PurchaseRequest, PurchaseRequestDetail, Role, StockBalance,
                              StockIssue, StockIssueDetail, StockOpname, StockOpnameDetail, StockReceipt,
                              StockReceiptDetail, StockReturn, StockReturnDetail, StockTransfer,
                              StockTransferDetail, Supplier, SupplierItem, User, Warehouse)
from inventory.permissions import DEMO_ACCOUNTS, DEMO_PASSWORD, ROLE_DEFS
from inventory.services import audit, notifications, summary
from inventory.services import stock as S
from inventory.services import workflow as W
from inventory.services.numbering import next_number

DAYS = 120
TODAY = date.today()
START = TODAY - timedelta(days=DAYS)

CATEGORIES = [
    ("BMHP", "Bahan Medis Habis Pakai (BMHP)", "syringe", "Spuit, kasa, jarum, benang bedah, dan bahan habis pakai klinis."),
    ("AKHP", "Alat Kesehatan Habis Pakai", "stethoscope", "Kateter, selang, masker oksigen, dan alat kesehatan sekali pakai."),
    ("APD", "Alat Pelindung Diri", "shield-check", "Sarung tangan, masker, gaun, dan pelindung wajah."),
    ("LAB", "Reagen Laboratorium", "flask-conical", "Reagen, strip, tabung sampel, dan rapid test."),
    ("STR", "Perlengkapan Sterilisasi", "sparkles", "Pouch, indikator, dan bahan sterilisasi CSSD."),
    ("CLN", "Perlengkapan Kebersihan", "spray-can", "Disinfektan, sabun, kantong limbah medis."),
    ("LIN", "Linen Rumah Sakit", "bed-double", "Sprei, sarung bantal, gaun pasien, duk operasi."),
    ("ATK", "Alat Tulis Kantor", "pencil", "Kertas, tinta, label, dan perlengkapan administrasi."),
    ("SPR", "Suku Cadang Alat Kesehatan", "wrench", "Sensor, kabel, manset, dan aksesoris alat."),
    ("UMM", "Perlengkapan Umum", "box", "Baterai, lampu, dan perlengkapan umum lainnya."),
]
HOME = {"BMHP": "GM", "AKHP": "GM", "APD": "GM", "STR": "GM", "LAB": "LAB",
        "CLN": "GN", "LIN": "GN", "ATK": "GN", "SPR": "GN", "UMM": "GN"}

WAREHOUSES = [
    ("GP", "Gudang Pusat", "Gudang", "Hendra Saputra", "Gudang penerimaan utama seluruh barang rumah sakit."),
    ("GM", "Gudang Medis", "Gudang", "Sri Wahyuni", "Penyimpanan barang medis dan alat kesehatan."),
    ("GN", "Gudang Nonmedis", "Gudang", "Agus Salim", "Penyimpanan perlengkapan nonmedis, linen, dan ATK."),
    ("LAB", "Penyimpanan Laboratorium", "Laboratorium", "Nanda Pratiwi", "Depo reagen dan bahan laboratorium."),
    ("UNT", "Penyimpanan Unit Pelayanan", "Unit Pelayanan", "Koordinator Unit", "Stok pakai di unit pelayanan (IGD, rawat inap, ICU, IBS)."),
]
DEPARTMENTS = [
    ("IGD", "Instalasi Gawat Darurat", "UNT"), ("RNP", "Rawat Inap", "UNT"), ("RJL", "Rawat Jalan", "UNT"),
    ("ICU", "ICU", "UNT"), ("IBS", "Instalasi Bedah Sentral", "UNT"), ("LAB", "Laboratorium", "LAB"),
    ("RAD", "Radiologi", "UNT"), ("CSSD", "CSSD", "UNT"), ("FAR", "Farmasi", "UNT"), ("ADM", "Administrasi", "GN"),
]
SUPPLIERS = [
    ("PT Medika Prima Sejahtera", "Budi Hartono", "Jakarta Timur", "BMHP, Alkes", 5),
    ("PT Sehat Nusantara Farma", "Lilis Suryani", "Tangerang", "APD", 7),
    ("CV Alkes Mandiri", "Joko Santoso", "Surabaya", "Alkes habis pakai", 4),
    ("PT Bio Diagnostika Indonesia", "Dr. Ratna Dewi", "Bandung", "Reagen Laboratorium", 10),
    ("PT Steril Jaya Abadi", "Tono Wijaya", "Sidoarjo", "Sterilisasi", 6),
    ("PT Bersih Sentosa", "Eka Putri", "Surabaya", "Kebersihan", 3),
    ("CV Tekstil Husada", "Hesti Rahayu", "Solo", "Linen", 8),
    ("PT Kantor Maju Bersama", "Dedi Kurniawan", "Jakarta Barat", "ATK dan umum", 3),
    ("PT Teknik Medika Utama", "Ir. Fajar Nugroho", "Semarang", "Suku cadang alkes", 14),
    ("PT Global Medisindo", "Maria Gunawan", "Jakarta Selatan", "BMHP, APD (cadangan)", 7),
]

# name, cat, unit, price, kind, shelf_days (None = no expiry), brand, daily use, supplier idx, variants
ITEMS = [
    ("Syringe", "BMHP", "Box", 95000, "Medis", 1095, "OneMed", 5, 0, ["1 mL", "3 mL", "5 mL", "10 mL", "20 mL"]),
    ("Needle", "BMHP", "Box", 45000, "Medis", 1095, "OneMed", 3, 0, ["23G", "25G"]),
    ("IV Cannula", "BMHP", "Box", 185000, "Medis", 1095, "Jelco", 3, 0, ["18G", "20G", "22G", "24G"]),
    ("Infusion Set", "BMHP", "Box", 210000, "Medis", 1095, "Terumo", 4, 0, ["Dewasa", "Anak"]),
    ("Blood Transfusion Set", "BMHP", "Box", 260000, "Medis", 1095, "Terumo", 1, 0, None),
    ("Sterile Gauze", "BMHP", "Pack", 18000, "Medis", 1460, "Husada", 25, 0, ["10x10 cm", "16x16 cm"]),
    ("Alcohol Swab", "BMHP", "Box", 22000, "Medis", 730, "OneMed", 15, 0, None),
    ("Plester Hipoalergenik", "BMHP", "Roll", 16000, "Medis", 1095, "Hypafix", 12, 9, ["1.25 cm", "2.5 cm"]),
    ("Elastic Bandage", "BMHP", "Roll", 14000, "Medis", 1460, "Husada", 6, 9, ["4 inch", "6 inch"]),
    ("Surgical Blade", "BMHP", "Box", 120000, "Medis", 1825, "Feather", 2, 0, ["No. 11", "No. 15", "No. 22"]),
    ("Suture Silk 3-0", "BMHP", "Box", 155000, "Medis", 1460, "Ethicon", 2, 0, None),
    ("Suture Chromic Catgut 2-0", "BMHP", "Box", 175000, "Medis", 1460, "Ethicon", 2, 0, None),
    ("Foley Catheter", "AKHP", "Pcs", 28000, "Medis", 1095, "Rusch", 5, 2, ["14 Fr", "16 Fr", "18 Fr"]),
    ("Nasogastric Tube", "AKHP", "Pcs", 9500, "Medis", 1095, "Romsons", 4, 2, ["12 Fr", "16 Fr"]),
    ("Urine Bag", "AKHP", "Pcs", 7500, "Medis", 1095, "Romsons", 8, 2, None),
    ("Oxygen Mask Adult", "AKHP", "Pcs", 12500, "Medis", 1095, "Intersurgical", 6, 2, None),
    ("Nasal Cannula Adult", "AKHP", "Pcs", 11000, "Medis", 1095, "Intersurgical", 8, 2, None),
    ("Suction Catheter", "AKHP", "Pcs", 6500, "Medis", 1095, "Romsons", 6, 2, ["12 Fr", "14 Fr"]),
    ("ECG Electrode", "AKHP", "Pack", 65000, "Medis", 730, "3M", 4, 2, None),
    ("Ultrasound Gel", "AKHP", "Bottle", 38000, "Medis", 1095, "Aquasonic", 3, 2, None),
    ("Lancet", "AKHP", "Box", 48000, "Medis", 1095, "Accu-Chek", 3, 2, None),
    ("Endotracheal Tube", "AKHP", "Pcs", 42000, "Medis", 1095, "Portex", 1, 2, ["6.5 mm", "7.0 mm", "7.5 mm"]),
    ("Surgical Gloves", "APD", "Box", 185000, "Medis", 1095, "Sensi", 6, 1, ["6.5", "7.0", "7.5", "8.0"]),
    ("Examination Gloves", "APD", "Box", 88000, "Medis", 1095, "Sensi", 12, 1, ["S", "M", "L"]),
    ("Surgical Mask", "APD", "Box", 42000, "Medis", 1095, "OneMed", 14, 1, None),
    ("N95 Mask", "APD", "Box", 310000, "Medis", 1095, "3M", 3, 1, None),
    ("Disposable Gown", "APD", "Pcs", 24000, "Medis", 1460, "Husada", 15, 1, None),
    ("Face Shield", "APD", "Pcs", 9500, "Medis", None, "SafeVision", 6, 9, None),
    ("Head Cap", "APD", "Pack", 28000, "Medis", 1460, "OneMed", 5, 1, None),
    ("Shoe Cover", "APD", "Pack", 32000, "Medis", 1460, "OneMed", 4, 1, None),
    ("Plastic Apron", "APD", "Pack", 36000, "Medis", 1460, "OneMed", 3, 1, None),
    ("Safety Goggles", "APD", "Pcs", 45000, "Medis", None, "SafeVision", 1, 9, None),
    ("Glucose Reagent", "LAB", "Kit", 385000, "Medis", 270, "BioSys", 3, 3, None),
    ("Creatinine Reagent", "LAB", "Kit", 420000, "Medis", 270, "BioSys", 2, 3, None),
    ("Urea Reagent", "LAB", "Kit", 395000, "Medis", 270, "BioSys", 2, 3, None),
    ("SGOT Reagent", "LAB", "Kit", 410000, "Medis", 270, "BioSys", 2, 3, None),
    ("SGPT Reagent", "LAB", "Kit", 410000, "Medis", 270, "BioSys", 2, 3, None),
    ("Cholesterol Reagent", "LAB", "Kit", 365000, "Medis", 270, "BioSys", 2, 3, None),
    ("Hematology Diluent", "LAB", "Bottle", 520000, "Medis", 365, "Sysmex", 1, 3, None),
    ("Urinalysis Strip", "LAB", "Bottle", 175000, "Medis", 365, "Combur", 3, 3, None),
    ("Blood Collection Tube", "LAB", "Box", 135000, "Medis", 730, "BD", 6, 3, ["EDTA", "Heparin", "Plain", "Citrate"]),
    ("Rapid Test HBsAg", "LAB", "Box", 240000, "Medis", 540, "Wondfo", 1, 3, None),
    ("Rapid Test Dengue", "LAB", "Box", 380000, "Medis", 540, "Wondfo", 2, 3, None),
    ("Microscope Slide", "LAB", "Box", 55000, "Medis", None, "Sail", 1, 3, None),
    ("Pipette Tip", "LAB", "Pack", 98000, "Medis", None, "Axygen", 2, 3, None),
    ("Control Serum", "LAB", "Kit", 560000, "Medis", 365, "BioSys", 1, 3, None),
    ("Sterilization Pouch", "STR", "Box", 85000, "Medis", 1095, "Steriking", 4, 4, ["7.5x13 cm", "10x20 cm", "15x30 cm"]),
    ("Sterilization Indicator Tape", "STR", "Roll", 24000, "Medis", 730, "3M", 3, 4, None),
    ("Chemical Indicator Strip", "STR", "Pack", 145000, "Medis", 730, "Steriking", 1, 4, None),
    ("Biological Indicator Kit", "STR", "Kit", 650000, "Medis", 365, "3M", 1, 4, None),
    ("Enzymatic Detergent", "STR", "Liter", 175000, "Medis", 730, "Cidezyme", 2, 4, None),
    ("Sterilization Wrap", "STR", "Roll", 210000, "Medis", 1460, "Steriking", 1, 4, None),
    ("Disinfectant Surface", "CLN", "Liter", 68000, "Nonmedis", 730, "Bersih+", 14, 5, None),
    ("Hand Sanitizer", "CLN", "Liter", 52000, "Nonmedis", 730, "Bersih+", 12, 5, None),
    ("Hand Soap", "CLN", "Liter", 36000, "Nonmedis", 730, "Bersih+", 10, 5, None),
    ("Floor Cleaner", "CLN", "Liter", 28000, "Nonmedis", 730, "Bersih+", 12, 5, None),
    ("Medical Waste Bag", "CLN", "Roll", 48000, "Nonmedis", None, "EcoMed", 9, 5, ["Kuning", "Hitam"]),
    ("Sharps Container", "CLN", "Pcs", 32000, "Medis", None, "EcoMed", 5, 5, None),
    ("Chlorine Tablet", "CLN", "Bottle", 65000, "Nonmedis", 730, "Bersih+", 1, 5, None),
    ("Tissue Roll", "CLN", "Pack", 42000, "Nonmedis", None, "Paseo", 8, 5, None),
    ("Mop Head", "CLN", "Pcs", 35000, "Nonmedis", None, "Bersih+", 1, 5, None),
    ("Bed Sheet", "LIN", "Pcs", 95000, "Nonmedis", None, "Husada Textile", 6, 6, None),
    ("Pillow Case", "LIN", "Pcs", 38000, "Nonmedis", None, "Husada Textile", 5, 6, None),
    ("Patient Gown", "LIN", "Pcs", 85000, "Nonmedis", None, "Husada Textile", 4, 6, None),
    ("Surgical Drape", "LIN", "Set", 145000, "Medis", None, "Husada Textile", 2, 6, None),
    ("Hospital Blanket", "LIN", "Pcs", 120000, "Nonmedis", None, "Husada Textile", 1, 6, None),
    ("Hospital Towel", "LIN", "Pcs", 42000, "Nonmedis", None, "Husada Textile", 3, 6, None),
    ("HVS Paper A4", "ATK", "Pack", 58000, "Nonmedis", None, "SiDU", 15, 7, None),
    ("Ballpoint Pen", "ATK", "Box", 36000, "Nonmedis", None, "Standard", 1, 7, None),
    ("Plastic Folder", "ATK", "Pack", 28000, "Nonmedis", None, "Bantex", 2, 7, None),
    ("Thermal Paper Roll", "ATK", "Roll", 12000, "Nonmedis", None, "Epson", 8, 7, None),
    ("Printer Ink", "ATK", "Bottle", 85000, "Nonmedis", None, "Epson", 1, 7, None),
    ("Label Roll", "ATK", "Roll", 32000, "Nonmedis", None, "Zebra", 2, 7, None),
    ("Staples Refill", "ATK", "Box", 8000, "Nonmedis", None, "Max", 1, 7, None),
    ("SpO2 Sensor", "SPR", "Pcs", 320000, "Medis", None, "Nellcor", 1, 8, None),
    ("ECG Patient Cable", "SPR", "Pcs", 450000, "Medis", None, "Philips", 1, 8, None),
    ("BP Cuff Adult", "SPR", "Pcs", 185000, "Medis", None, "Welch Allyn", 1, 8, None),
    ("Thermometer Probe", "SPR", "Pcs", 210000, "Medis", None, "Philips", 1, 8, None),
    ("Oxygen Flowmeter", "SPR", "Pcs", 275000, "Medis", None, "Ohio", 1, 8, None),
    ("Suction Jar", "SPR", "Pcs", 165000, "Medis", None, "Ohio", 1, 8, None),
    ("Battery AA", "UMM", "Pack", 32000, "Nonmedis", 1095, "Alkaline", 5, 7, None),
    ("Battery AAA", "UMM", "Pack", 30000, "Nonmedis", 1095, "Alkaline", 4, 7, None),
    ("LED Lamp", "UMM", "Pcs", 28000, "Nonmedis", None, "Philips", 1, 7, None),
    ("Plastic Cup", "UMM", "Pack", 18000, "Nonmedis", None, "Clear", 6, 7, None),
    ("Trash Bag", "UMM", "Roll", 22000, "Nonmedis", None, "EcoMed", 7, 5, None),
    ("Plastic Bag", "UMM", "Pack", 15000, "Nonmedis", None, "Clear", 6, 7, None),
]

DEPT_BY_CAT = {
    "LAB": [("LAB", 1.0)], "STR": [("CSSD", 0.7), ("IBS", 0.3)], "ATK": [("ADM", 0.6), ("RJL", 0.2), ("FAR", 0.2)],
    "LIN": [("RNP", 0.5), ("ICU", 0.2), ("IBS", 0.2), ("IGD", 0.1)], "UMM": [("ADM", 0.3), ("RNP", 0.3), ("RJL", 0.4)],
    "CLN": [("RNP", 0.3), ("IGD", 0.2), ("ICU", 0.2), ("IBS", 0.15), ("RJL", 0.15)],
    "SPR": [("ICU", 0.4), ("IGD", 0.3), ("RAD", 0.3)],
}
DEFAULT_DEPT = [("IGD", 0.3), ("RNP", 0.25), ("ICU", 0.15), ("IBS", 0.15), ("RJL", 0.1), ("RAD", 0.05)]

# scenario items are protected from random request / return flows
SCENARIO = ("Examination Gloves M", "Surgical Mask", "Face Shield", "Syringe 3 mL", "N95 Mask", "HVS Paper A4",
            "Rapid Test Dengue", "Glucose Reagent", "Control Serum", "Urinalysis Strip", "Alcohol Swab", "Hand Sanitizer")


def T(day, hh=9, mm=0):
    return datetime.combine(day, time(hh, mm))


class Ctx:
    pass


def wrand(pairs):
    r, acc = random.random(), 0.0
    for k, w in pairs:
        acc += w
        if r <= acc:
            return k
    return pairs[-1][0]


# ------------------------------------------------------------------ master data
def build_master(c):
    for key, name, desc in ROLE_DEFS:
        db.session.add(Role(key=key, name=name, description=desc))
    c.wh = {}
    for code, name, typ, pic, desc in WAREHOUSES:
        c.wh[code] = Warehouse(code=code, name=name, type=typ, pic_name=pic, description=desc)
        db.session.add(c.wh[code])
    db.session.flush()
    c.dept = {}
    for code, name, wh in DEPARTMENTS:
        c.dept[code] = Department(code=code, name=name, warehouse_id=c.wh[wh].id)
        db.session.add(c.dept[code])
    c.cat = {}
    for code, name, icon, desc in CATEGORIES:
        c.cat[code] = Category(code=code, name=name, icon=icon, description=desc)
        db.session.add(c.cat[code])
    c.sup = []
    for i, (name, cp, city, cat, lead) in enumerate(SUPPLIERS, 1):
        s = Supplier(code=f"SUP-{i:03d}", name=name, contact_person=cp, phone=f"+62 21 5{random.randint(100, 999)} {random.randint(1000, 9999)}",
                     email=f"sales{i}@{name.lower().replace('pt ', '').replace('cv ', '').replace(' ', '')}.example",
                     address=f"Jl. Industri No. {random.randint(1, 99)}, {city}", category_note=cat, lead_time_days=lead)
        db.session.add(s)
        c.sup.append(s)
    db.session.flush()
    c.users = {}
    db.session.flush()
    roles = {r.key: r for r in Role.query.all()}
    for uname, full, role in DEMO_ACCOUNTS:
        u = User(username=uname, email=f"{uname}@medvora.example", full_name=full, role_id=roles[role].id,
                 department_id=c.dept["IGD"].id if role == "unit" else None, last_login=None)
        u.set_password(DEMO_PASSWORD)
        db.session.add(u)
        c.users[uname] = u
    for uname, full, dcode in [("unit_icu", "Putri Maharani", "ICU"), ("unit_ibs", "Yoga Pratama", "IBS"),
                               ("unit_lab", "Citra Ayu", "LAB"), ("unit_rnp", "Fitri Handayani", "RNP")]:
        u = User(username=uname, email=f"{uname}@medvora.example", full_name=full, role_id=roles["unit"].id,
                 department_id=c.dept[dcode].id)
        u.set_password(DEMO_PASSWORD)
        db.session.add(u)
        c.users[uname] = u
    db.session.flush()
    c.items, c.shelf, c.daily, c.by_name = [], {}, {}, {}
    n = 0
    for name, cat, unit, price, kind, shelf, brand, daily, sidx, variants in ITEMS:
        for vi, var in enumerate(variants or [None]):
            n += 1
            full = f"{name} {var}" if var else name
            sup = c.sup[sidx]
            share = daily / (len(variants) if variants and len(variants) > 1 else 1) if variants else daily
            share = max(1.0, round(daily * (1.2 if vi == 0 and variants else 1.0) / (1 if not variants else max(1, len(variants) * 0.6)), 1)) if variants else daily
            p = round(price * (1 + 0.04 * vi) / 500) * 500 or price
            lead = sup.lead_time_days
            safety = max(2, round(share * 3))
            mn = max(safety + 2, round(share * (lead + 6)))
            mx = max(mn * 2, round(share * 40))
            it = Item(code=f"BRG-{n:04d}", name=full, category_id=c.cat[cat].id, kind=kind, brand=brand, unit=unit,
                      description=f"{full} - {unit}, {c.cat[cat].name}", unit_price=p, min_stock=mn, max_stock=mx,
                      safety_stock=safety, supplier_id=sup.id, has_expiry=shelf is not None, barcode=f"899{n:09d}")
            db.session.add(it)
            db.session.flush()
            db.session.add(SupplierItem(supplier_id=sup.id, item_id=it.id, price=p))
            c.items.append(it)
            c.shelf[it.id] = shelf
            c.daily[it.id] = share
            c.by_name[full] = it
    db.session.flush()
    c.cat_of = {it.id: next(k for k, v in c.cat.items() if v.id == it.category_id) for it in c.items}


# ------------------------------------------------------------------ transaction helpers
def make_receipt(c, day, supplier, wh, lines, po=None, user=None, note=None):
    user = user or c.users["gudang"]
    r = StockReceipt(number=next_number("GR", StockReceipt, day), receipt_date=day,
                     supplier_id=supplier.id if supplier else None, po_id=po.id if po else None,
                     warehouse_id=wh.id, received_by_id=user.id, status="Draft", notes=note,
                     delivery_note=f"SJ/{day:%y%m%d}/{random.randint(100, 999)}")
    db.session.add(r)
    db.session.flush()
    for item, qty, cost, batch_no, expiry, cond in lines:
        r.details.append(StockReceiptDetail(item_id=item.id, quantity=qty, unit_cost=cost, batch_no=batch_no,
                                            expiry_date=expiry, condition=cond))
    S.confirm_receipt(r, user, when=T(day, 9, random.randint(0, 50)))
    return r


def make_issue(c, day, wh, dept, lines, purpose="Pemakaian Unit", consumption=True, user=None):
    user = user or c.users["gudang"]
    iss = StockIssue(number=next_number("GI", StockIssue, day), issue_date=day, warehouse_id=wh.id,
                     department_id=dept.id if dept else None, purpose=purpose, is_consumption=consumption,
                     issued_by_id=user.id)
    db.session.add(iss)
    db.session.flush()
    for item, qty in lines:
        iss.details.append(StockIssueDetail(item_id=item.id, quantity=qty))
    S.confirm_issue(iss, user, when=T(day, 10, random.randint(0, 50)))
    return iss


def make_transfer(c, day, src, dst, lines, user=None, receive=True, stop=None, request=None):
    """lines: (item, qty). Clamps to available stock. stop in (None, 'draft', 'ready', 'transit')."""
    user = user or c.users["gudang"]
    clean = []
    for item, qty in lines:
        a = S.available_for_item(item.id, src.id, day)
        q = min(qty, a)
        if q > 0:
            clean.append((item, q))
    if not clean:
        return None
    tr = StockTransfer(number=next_number("DST", StockTransfer, day), source_id=src.id, dest_id=dst.id,
                       transfer_date=day, status="Draft", sender_id=user.id)
    db.session.add(tr)
    db.session.flush()
    for item, q in clean:
        tr.details.append(StockTransferDetail(item_id=item.id, quantity=q))
    if stop == "draft":
        return tr
    S.prepare_transfer(tr, user, T(day, 8, 10))
    if stop == "ready":
        return tr
    S.dispatch_transfer(tr, user, T(day, 8, 40))
    if stop == "transit":
        return tr
    S.receive_transfer(tr, c.users["unit"] if dst.code == "UNT" else user, T(day, 11, 15))
    return tr


# ------------------------------------------------------------------ simulation
def opening(c):
    day = START
    audit._override["t"] = T(day)
    by_sup = defaultdict(list)
    for it in c.items:
        qty = max(4, round(c.daily[it.id] * 50))
        shelf = c.shelf[it.id]
        expiry = day + timedelta(days=int(shelf * random.uniform(0.7, 0.95))) if shelf else None
        by_sup[it.supplier_id].append((it, qty, it.unit_price, f"OPN-{it.code[-4:]}", expiry, "Baik"))
    sup_by_id = {s.id: s for s in c.sup}
    for sid, lines in by_sup.items():
        make_receipt(c, day, sup_by_id[sid], c.wh["GP"], lines, note="Saldo awal sistem MEDVORA")
    for code in ("GM", "GN", "LAB"):
        lines = [(it, round(c.daily[it.id] * 22)) for it in c.items if HOME[c.cat_of[it.id]] == code]
        make_transfer(c, day, c.wh["GP"], c.wh[code], lines)
    for code in ("GM", "GN"):
        lines = [(it, round(c.daily[it.id] * 8)) for it in c.items if HOME[c.cat_of[it.id]] == code]
        make_transfer(c, day, c.wh[code], c.wh["UNT"], lines)


def replenish(c, day, idx):
    audit._override["t"] = T(day, 8)
    if idx % 4 == 0:
        for code in ("GM", "GN"):
            lines = []
            for it in c.items:
                if HOME[c.cat_of[it.id]] != code:
                    continue
                if S.available_for_item(it.id, c.wh["UNT"].id, day) < c.daily[it.id] * 4:
                    lines.append((it, round(c.daily[it.id] * 9)))
            if lines:
                make_transfer(c, day, c.wh[code], c.wh["UNT"], lines)
    if idx % 7 == 2:
        for code in ("GM", "GN", "LAB"):
            lines = []
            for it in c.items:
                if HOME[c.cat_of[it.id]] != code:
                    continue
                if S.available_for_item(it.id, c.wh[code].id, day) < c.daily[it.id] * 12:
                    lines.append((it, round(c.daily[it.id] * 20)))
            if lines:
                make_transfer(c, day, c.wh["GP"], c.wh[code], lines)


def consume(c, day):
    audit._override["t"] = T(day, 10)
    weekend = day.weekday() >= 5
    plan = defaultdict(list)
    for it in c.items:
        d = c.daily[it.id]
        cat = c.cat_of[it.id]
        p = 0.65 if d >= 6 else (0.4 if d >= 2 else 0.22)
        if weekend:
            p *= 0.55
        if random.random() > p:
            continue
        qty = max(1, round(d * random.uniform(0.4, 1.6) / p))
        dept = wrand(DEPT_BY_CAT.get(cat, DEFAULT_DEPT))
        home = HOME[cat]
        prefs = ["LAB", "GP"] if home == "LAB" else (["UNT", home, "GP"] if random.random() < 0.8 else [home, "UNT", "GP"])
        if cat in ("ATK", "UMM") and dept == "ADM":
            prefs = ["GN", "GP"]
        for w in prefs:
            a = S.available_for_item(it.id, c.wh[w].id, day)
            if a > 0:
                plan[(w, dept)].append((it, min(qty, a)))
                break
    for (w, dept), lines in plan.items():
        # one line per item per issue
        merged = defaultdict(int)
        for it, q in lines:
            merged[it] += q
        make_issue(c, day, c.wh[w], c.dept[dept], list(merged.items()), user=c.users["gudang"])


def plan_procurement(c, day, idx):
    audit._override["t"] = T(day, 14)
    summ = summary.stock_summary()
    outstanding = summary.outstanding_po_by_item()
    by_sup = defaultdict(list)
    for it in c.items:
        s = summ[it.id]
        pos = s["A"] + outstanding.get(it.id, 0)
        if pos <= it.min_stock * 1.7:
            qty = max(1, it.max_stock - pos)
            by_sup[it.supplier_id].append((it, qty))
    sup_by_id = {s.id: s for s in c.sup}
    for sid, lines in by_sup.items():
        sup = sup_by_id[sid]
        po = PurchaseOrder(number=next_number("PO", PurchaseOrder, day), order_date=day, supplier_id=sid,
                           eta_date=day + timedelta(days=sup.lead_time_days + 2), status="Draft",
                           created_by_id=c.users["pengadaan"].id, notes="Pengadaan rutin berdasarkan reorder point")
        db.session.add(po)
        db.session.flush()
        for it, q in lines:
            po.details.append(PurchaseOrderDetail(item_id=it.id, quantity=q, unit_price=it.unit_price))
        age = DAYS - idx
        if age >= 1:
            W.submit_po(po, c.users["pengadaan"])
        if age >= 2:
            W.approve_po(po, c.users["kepala"], when=T(day + timedelta(days=1), 9))
        if age >= 3:
            W.order_po(po, c.users["pengadaan"], when=T(day + timedelta(days=2), 9))
            ridx = idx + 2 + sup.lead_time_days + random.choice([0, 0, 1, 2])
            if random.random() < 0.25:
                c.events[min(ridx, DAYS + 30)].append(("po", po.id, 0.6))
                c.events[min(ridx + 6, DAYS + 30)].append(("po", po.id, 1.0))
            else:
                c.events[min(ridx, DAYS + 30)].append(("po", po.id, 1.0))


def receive_po(c, po_id, frac, day):
    po = db.session.get(PurchaseOrder, po_id)
    if po.status not in ("Ordered", "Partially Received"):
        return
    audit._override["t"] = T(day, 9)
    lines = []
    for d in po.details:
        if d.remaining <= 0:
            continue
        q = d.remaining if frac >= 1 else max(1, int(d.remaining * frac))
        shelf = c.shelf[d.item_id]
        exp = day + timedelta(days=int(shelf * random.uniform(0.75, 0.98))) if shelf else None
        lines.append((d.item, q, d.unit_price, f"B{day:%y%m%d}-{po.id:03d}", exp, "Baik"))
    if lines:
        make_receipt(c, day, po.supplier, c.wh["GP"], lines, po=po, user=c.users["pengadaan"])


def scenario_receipt(c, day, name, qty, expiry, batch_no):
    audit._override["t"] = T(day, 9)
    it = c.by_name[name]
    make_receipt(c, day, it.supplier, c.wh["GP"], [(it, qty, it.unit_price, batch_no, expiry, "Baik")],
                 note="Penerimaan di luar PO (donasi/tukar guling)")


def make_opname(c, day, wh, n, final="Selesai"):
    audit._override["t"] = T(day, 15)
    op = StockOpname(number=next_number("SO", StockOpname, day), opname_date=day, warehouse_id=wh.id,
                     counted_by_id=c.users["gudang"].id, counted_at=T(day, 13), status="Draft",
                     notes="Stock opname periodik")
    db.session.add(op)
    db.session.flush()
    bals = StockBalance.query.filter(StockBalance.warehouse_id == wh.id, StockBalance.quantity > 3).all()
    random.shuffle(bals)
    for b in bals[:n]:
        diff = random.choice([0, 0, 0, -1, -2, 1, -3])
        phys = max(b.reserved + b.quarantined, b.quantity + diff)
        diff = phys - b.quantity
        reason = {0: "", -1: "Selisih penghitungan", -2: "Barang rusak saat penyimpanan", -3: "Pengeluaran belum tercatat", 1: "Kesalahan pencatatan penerimaan"}.get(diff, "Selisih penghitungan") if diff else ""
        op.details.append(StockOpnameDetail(item_id=b.item_id, batch_id=b.batch_id, system_qty=b.quantity,
                                            physical_qty=phys, difference=diff, reason=reason))
    if final == "Draft":
        return op
    S.submit_opname(op, c.users["gudang"])
    if final == "Menunggu Persetujuan":
        return op
    S.approve_opname(op, c.users["kepala"])
    S.apply_opname(op, c.users["kepala"], when=T(day, 16))
    return op


def simulate(c):
    c.events = defaultdict(list)
    dengue = c.by_name["Rapid Test Dengue"]
    glucose = c.by_name["Glucose Reagent"]
    strip = c.by_name["Urinalysis Strip"]
    swab = c.by_name["Alcohol Swab"]
    sanit = c.by_name["Hand Sanitizer"]
    # scenario: (day idx, item, qty, expiry, batch)
    c.events[18].append(("scen", "Rapid Test Dengue", round(c.daily[dengue.id] * 82 + 90), START + timedelta(days=100), "RTD-A2611"))
    c.events[85].append(("scen", "Glucose Reagent", round(c.daily[glucose.id] * 38 + 120), TODAY + timedelta(days=7), "GLU-N7"))
    c.events[80].append(("scen", "Urinalysis Strip", round(c.daily[strip.id] * 42 + 70), TODAY + timedelta(days=24), "URI-S25"))
    c.events[60].append(("scen", "Alcohol Swab", round(c.daily[swab.id] * 70 + 80), TODAY + timedelta(days=62), "ALC-P60"))
    c.events[40].append(("scen", "Hand Sanitizer", round(c.daily[sanit.id] * 85 + 80), TODAY + timedelta(days=45), "HSN-P45"))
    for i in range(DAYS + 1):
        day = START + timedelta(days=i)
        for ev in c.events.get(i, []):
            if ev[0] == "po":
                receive_po(c, ev[1], ev[2], day)
            else:
                scenario_receipt(c, day, ev[1], ev[2], ev[3], ev[4])
        if i == 0:
            opening(c)
        else:
            replenish(c, day, i)
            consume(c, day)
            if i % 5 == 3:
                plan_procurement(c, day, i)
            if i in (55, 100):
                make_opname(c, day, c.wh["GM"] if i == 55 else c.wh["GN"], 10)
            if i == 30:
                make_damaged_supplier_return(c, day)
        if i % 10 == 0:
            db.session.commit()
    db.session.commit()


def make_damaged_supplier_return(c, day):
    audit._override["t"] = T(day, 11)
    it = c.by_name["Foley Catheter 16 Fr"]
    r = make_receipt(c, day, it.supplier, c.wh["GP"], [(it, 8, it.unit_price, f"DMG-{day:%y%m%d}", day + timedelta(days=900), "Rusak")],
                     note="Kemasan rusak saat diterima")
    batch = Batch.query.filter_by(item_id=it.id, batch_no=f"DMG-{day:%y%m%d}").first()
    ret = StockReturn(number=next_number("RT", StockReturn, day + timedelta(days=1)), return_date=day + timedelta(days=1),
                      type="Retur ke Supplier", reason_type="Rusak", ref_no=r.number, supplier_id=it.supplier_id,
                      warehouse_id=c.wh["GP"].id, user_id=c.users["gudang"].id, status="Draft", notes="Kemasan penyok/bocor")
    db.session.add(ret)
    db.session.flush()
    ret.details.append(StockReturnDetail(item_id=it.id, batch_id=batch.id, quantity=8, condition="Rusak", reason="Kemasan rusak"))
    S.process_return(ret, c.users["gudang"], when=T(day + timedelta(days=1), 10))


# ------------------------------------------------------------------ requests & other workflows
def pick_request_items(c, dept, n, source="GM"):
    cats = ("BMHP", "AKHP", "APD", "STR") if source == "GM" else ("CLN", "LIN", "ATK", "UMM")
    if dept == "CSSD":
        cats = ("STR",)
    pool = [it for it in c.items if it.name not in SCENARIO and c.cat_of[it.id] in cats
            and S.available_for_item(it.id, c.wh[source].id, TODAY) >= 8]
    picked = random.sample(pool, min(n, len(pool)))
    out = []
    for it in picked:
        avail = S.available_for_item(it.id, c.wh[source].id, TODAY)
        out.append((it, max(1, min(avail // 3, round(c.daily[it.id] * random.uniform(1.0, 2.5))))))
    return out


def make_request(c, dept_code, requester, days_ago, target, priority="Normal", items=None, qty_scale=1.0, source="GM"):
    day = TODAY - timedelta(days=days_ago)
    audit._override["t"] = T(day, 8)
    dept = c.dept[dept_code]
    req = InventoryRequest(number=next_number("REQ", InventoryRequest, day), request_date=day, department_id=dept.id,
                           requester_id=requester.id, priority=priority, needed_date=day + timedelta(days=3),
                           status="Draft", notes="Kebutuhan operasional unit")
    db.session.add(req)
    db.session.flush()
    for item, qty in (items or pick_request_items(c, dept_code, random.randint(2, 4), source)):
        req.details.append(InventoryRequestDetail(item_id=item.id, requested_qty=qty))
    if target == "Draft":
        return req
    W.submit_request(req, requester, T(day, 8, 30))
    if target == "Diajukan":
        return req
    audit._override["t"] = T(day, 11)
    if target == "Ditolak":
        W.reject_request(req, c.users["kepala"], "Permintaan melebihi kebutuhan periode berjalan; ajukan ulang dengan jumlah disesuaikan.", T(day, 11))
        return req
    W.approve_request(req, c.users["kepala"], when=T(day, 11))
    if target == "Disetujui":
        return req
    src = c.wh[source]
    audit._override["t"] = T(day + timedelta(hours=0), 13)
    tr = S.process_request(req, c.users["gudang"], src.id, when=T(day, 13))
    if target == "Diproses":
        return req
    S.dispatch_transfer(tr, c.users["gudang"], T(day, 15))
    if target == "Dikirim":
        return req
    S.receive_transfer(tr, requester, T(day, 16))
    if target == "Diterima":
        return req
    W.complete_request(req, c.users["gudang"])
    return req


def build_requests(c):
    u = c.users
    make_request(c, "IGD", u["unit"], 14, "Selesai", "Tinggi")
    make_request(c, "ICU", u["unit_icu"], 12, "Selesai", "Urgen")
    make_request(c, "IBS", u["unit_ibs"], 9, "Selesai")
    make_request(c, "RNP", u["unit_rnp"], 7, "Selesai", "Rendah", source="GN", items=[(c.by_name["Bed Sheet"], 20), (c.by_name["Pillow Case"], 20), (c.by_name["Hand Soap"], 12)])
    make_request(c, "RNP", u["unit_rnp"], 5, "Diterima")
    n95 = c.by_name["N95 Mask"]
    make_request(c, "ICU", u["unit_icu"], 4, "Selesai", "Urgen", items=[(n95, 400), (c.by_name["Disposable Gown"], 20)])  # partial fulfilment
    make_request(c, "IGD", u["unit"], 2, "Dikirim", "Tinggi")
    make_request(c, "IBS", u["unit_ibs"], 2, "Diproses", "Tinggi")
    make_request(c, "IGD", u["unit"], 1, "Disetujui")
    make_request(c, "RNP", u["unit_rnp"], 1, "Disetujui", source="GN", items=[(c.by_name["Floor Cleaner"], 20), (c.by_name["Tissue Roll"], 14)])
    make_request(c, "ICU", u["unit_icu"], 0, "Diajukan", "Urgen")
    make_request(c, "LAB", u["unit_lab"], 0, "Diajukan", items=[(c.by_name["Blood Collection Tube EDTA"], 6), (c.by_name["Pipette Tip"], 4)])
    make_request(c, "RJL", u["unit"], 0, "Diajukan", "Rendah")
    make_request(c, "IBS", u["unit_ibs"], 3, "Ditolak")
    make_request(c, "IGD", u["unit"], 0, "Draft")
    # standalone distributions (various statuses)
    day = TODAY
    gp, gm, gn, lab, unt = (c.wh[k] for k in ("GP", "GM", "GN", "LAB", "UNT"))
    audit._override["t"] = T(day, 9)
    make_transfer(c, day, gm, unt, [(c.by_name["Syringe 5 mL"], 6), (c.by_name["IV Cannula 20G"], 3)], stop="transit")
    make_transfer(c, day, gp, lab, [(c.by_name["Creatinine Reagent"], 2), (c.by_name["Urea Reagent"], 2)], stop="ready")
    make_transfer(c, day, gp, gn, [(c.by_name["Hand Soap"], 10)], stop="draft")
    t = make_transfer(c, TODAY - timedelta(days=3), gp, gm, [(c.by_name["Sterile Gauze 10x10 cm"], 5)], stop="ready")
    if t:
        S.cancel_transfer(t, c.users["gudang"], "Dialihkan ke permintaan lain")
    db.session.commit()


def build_procurement_extras(c):
    u = c.users
    sup = c.sup
    audit._override["t"] = T(TODAY - timedelta(days=13))
    # PR in several states
    def pr(days_ago, reason, lines, target, prio="Normal"):
        day = TODAY - timedelta(days=days_ago)
        audit._override["t"] = T(day, 10)
        p = PurchaseRequest(number=next_number("PR", PurchaseRequest, day), request_date=day, requester_id=u["pengadaan"].id,
                            reason=reason, priority=prio, status="Draft")
        db.session.add(p)
        db.session.flush()
        for it, q in lines:
            p.details.append(PurchaseRequestDetail(item_id=it.id, quantity=q, est_unit_cost=it.unit_price))
        if target == "Draft":
            return p
        W.submit_pr(p, u["pengadaan"])
        if target == "Pending Approval":
            return p
        if target == "Rejected":
            W.reject_pr(p, u["kepala"], "Anggaran periode ini dialokasikan untuk item prioritas lain.")
            return p
        W.approve_pr(p, u["kepala"])
        if target == "Approved":
            return p
        po = W.convert_pr_to_po(p, p.details[0].item.supplier, u["pengadaan"], when=T(day, 14))
        return p, po
    bn = c.by_name
    pr(10, "Persiapan lonjakan kasus IGD", [(bn["Examination Gloves M"], 200), (bn["Surgical Mask"], 150)], "Converted", "Tinggi")
    pr(4, "Stok N95 menipis", [(bn["N95 Mask"], 60)], "Approved", "Tinggi")
    pr(2, "Pengadaan reagen kimia klinik", [(bn["Glucose Reagent"], 40), (bn["Creatinine Reagent"], 30)], "Pending Approval")
    pr(1, "Kebutuhan ATK semester", [(bn["Ballpoint Pen"], 10)], "Rejected", "Rendah")
    pr(0, "Pengadaan face shield", [(bn["Face Shield"], 150)], "Draft", "Tinggi")
    # late PO and partially received PO and cancelled PO
    day = TODAY - timedelta(days=16)
    audit._override["t"] = T(day, 10)

    def po_with(sup_obj, lines, created_days_ago, target, eta_days_ago=None, eta_in=None):
        d0 = TODAY - timedelta(days=created_days_ago)
        po = PurchaseOrder(number=next_number("PO", PurchaseOrder, d0), order_date=d0, supplier_id=sup_obj.id,
                           eta_date=(TODAY - timedelta(days=eta_days_ago)) if eta_days_ago is not None else (TODAY + timedelta(days=eta_in or 5)),
                           status="Draft", created_by_id=u["pengadaan"].id, notes="Pengadaan tambahan")
        db.session.add(po)
        db.session.flush()
        for it, q in lines:
            po.details.append(PurchaseOrderDetail(item_id=it.id, quantity=q, unit_price=it.unit_price))
        if target == "Draft":
            return po
        W.submit_po(po, u["pengadaan"])
        if target == "Pending":
            return po
        W.approve_po(po, u["kepala"], when=T(d0 + timedelta(days=1), 9))
        if target == "Approved":
            return po
        if target == "Cancelled":
            W.cancel_po(po, u["pengadaan"], "Dibatalkan: supplier tidak dapat memenuhi")
            return po
        W.order_po(po, u["pengadaan"], when=T(d0 + timedelta(days=1), 11))
        return po
    late = po_with(sup[3], [(bn["Hematology Diluent"], 6), (bn["Cholesterol Reagent"], 12)], 16, "Ordered", eta_days_ago=4)
    part = po_with(sup[1], [(bn["Disposable Gown"], 200), (bn["Head Cap"], 40)], 12, "Ordered", eta_in=3)
    audit._override["t"] = T(TODAY - timedelta(days=5), 9)
    make_receipt(c, TODAY - timedelta(days=5), sup[1], c.wh["GP"],
                 [(bn["Disposable Gown"], 100, bn["Disposable Gown"].unit_price, f"B{TODAY - timedelta(days=5):%y%m%d}-PG", TODAY + timedelta(days=700), "Baik")],
                 po=part, user=u["pengadaan"])
    po_with(sup[7], [(bn["Thermal Paper Roll"], 40)], 8, "Cancelled")
    po_with(sup[5], [(bn["Floor Cleaner"], 40), (bn["Hand Soap"], 30)], 0, "Draft")
    db.session.commit()


def build_returns_and_expiry(c):
    u = c.users
    bn = c.by_name
    audit._override["t"] = T(TODAY - timedelta(days=9), 10)
    # Retur dari unit - good condition (back to usable stock)
    def ret(days_ago, rtype, reason, wh, dept, sup, lines, cond, status="Draft"):
        d = TODAY - timedelta(days=days_ago)
        audit._override["t"] = T(d, 11)
        r = StockReturn(number=next_number("RT", StockReturn, d), return_date=d, type=rtype, reason_type=reason,
                        warehouse_id=wh.id, department_id=dept.id if dept else None, supplier_id=sup.id if sup else None,
                        user_id=u["gudang"].id, status="Draft", notes=None)
        db.session.add(r)
        db.session.flush()
        for it, batch, q in lines:
            r.details.append(StockReturnDetail(item_id=it.id, batch_id=batch.id, quantity=q, condition=cond, reason=reason))
        if status != "Draft":
            S.process_return(r, u["gudang"], when=T(d, 12))
        return r
    def first_batch(item, wh):
        b = (StockBalance.query.join(Batch, Batch.id == StockBalance.batch_id)
             .filter(StockBalance.item_id == item.id, StockBalance.warehouse_id == wh.id, StockBalance.quantity > 0)
             .order_by(Batch.expiry_date).first())
        return b.batch if b else None
    unt, gm = c.wh["UNT"], c.wh["GM"]
    b1 = first_batch(bn["Sterile Gauze 16x16 cm"], unt)
    if b1:
        ret(8, "Retur dari Unit", "Lainnya", unt, c.dept["RNP"], None, [(bn["Sterile Gauze 16x16 cm"], b1, 2)], "Baik", "Selesai")
    b2 = first_batch(bn["Needle 23G"], unt)
    if b2:
        ret(6, "Retur dari Unit", "Rusak", unt, c.dept["IGD"], None, [(bn["Needle 23G"], b2, 1)], "Rusak", "Selesai")
    b3 = first_batch(bn["Plastic Apron"], gm)
    if b3:
        ret(1, "Retur ke Supplier", "Tidak Sesuai", gm, None, bn["Plastic Apron"].supplier, [(bn["Plastic Apron"], b3, 1)], "Baik", "Draft")
    # expired stock: return part to supplier, quarantine part, leave remainder as pending action
    dengue = bn["Rapid Test Dengue"]
    exp_rows = [b for b in StockBalance.query.filter_by(item_id=dengue.id).all() if b.batch.is_expired() and b.quantity > 0]
    exp_rows.sort(key=lambda b: -b.quantity)
    if exp_rows:
        b = exp_rows[0]
        q = min(15, b.quantity - b.reserved)
        if q > 0:
            ret(3, "Retur ke Supplier", "Kedaluwarsa", b.warehouse, None, dengue.supplier, [(dengue, b.batch, q)], "Kedaluwarsa", "Selesai")
        for extra in exp_rows[:2]:
            fq = extra.quantity - extra.quarantined - extra.reserved
            if fq > 5:
                S.quarantine(extra.id, min(fq, 10), u["gudang"], "Barang kedaluwarsa dipisahkan")
    db.session.commit()


def adjust_scenarios(c):
    """Create readable demo situations with legitimate non-consumption issues (aid to partner hospital)."""
    from inventory.services import insights
    bn = c.by_name
    audit._override["t"] = T(TODAY, 9)
    stats, _ = insights.consumption_stats()

    def reduce_to(name, target_available):
        it = bn[name]
        summ = summary.stock_summary()[it.id]
        remove = summ["A"] - target_available
        for code in ("GP", "GM", "GN", "LAB", "UNT"):
            if remove <= 0:
                break
            wh = c.wh[code]
            a = S.available_for_item(it.id, wh.id, TODAY)
            q = min(a, remove)
            if q > 0:
                make_issue(c, TODAY, wh, None, [(it, q)], purpose="Bantuan RS Jejaring", consumption=False, user=c.users["kepala"] if False else c.users["gudang"])
                remove -= q

    def adc(name):
        s = stats.get(bn[name].id)
        return s["adc"] if s else c.daily[bn[name].id]
    reduce_to("Examination Gloves M", round(adc("Examination Gloves M") * 4.5))
    reduce_to("Surgical Mask", round(adc("Surgical Mask") * 5.2))
    reduce_to("Face Shield", 0)
    reduce_to("Syringe 3 mL", max(1, bn["Syringe 3 mL"].safety_stock - 1))
    reduce_to("N95 Mask", bn["N95 Mask"].min_stock - 1 if bn["N95 Mask"].min_stock - 1 > bn["N95 Mask"].safety_stock else bn["N95 Mask"].safety_stock + 1)
    hv = bn["HVS Paper A4"]
    audit._override["t"] = T(TODAY - timedelta(days=1), 10)
    make_receipt(c, TODAY - timedelta(days=1), hv.supplier, c.wh["GN"], [(hv, hv.max_stock * 2, hv.unit_price, "HVS-BULK-01", None, "Baik")],
                 note="Pembelian kontrak tahunan (kelebihan stok disengaja untuk demo)")
    # quarantine a whole item stock -> status Karantina
    cs = bn["Control Serum"]
    for b in StockBalance.query.filter_by(item_id=cs.id).all():
        free = b.quantity - b.reserved - b.quarantined
        if free > 0:
            S.quarantine(b.id, free, c.users["gudang"], "Menunggu verifikasi mutu supplier")
    db.session.commit()


def build_current_opnames(c):
    make_opname(c, TODAY - timedelta(days=1), c.wh["GM"], 8, final="Menunggu Persetujuan")
    make_opname(c, TODAY, c.wh["LAB"], 6, final="Draft")
    db.session.commit()


# ------------------------------------------------------------------ entry point
class SeedNotAllowed(RuntimeError):
    """Raised when demo seeding is attempted where it must never run (production)."""


def _guard_seed(force):
    """Single choke point for every seed path (CLI, reset-demo, settings page, `python seed.py`)."""
    from flask import current_app
    cfg = current_app.config
    if cfg.get("ENV_NAME") == "production":
        raise SeedNotAllowed("Seed data demo dinonaktifkan pada lingkungan produksi (tidak ada seed maupun --force).")
    if force and not cfg.get("DEMO_MODE"):
        raise SeedNotAllowed("--force (menghapus semua tabel) hanya diizinkan bila MEDVORA_DEMO_MODE=1.")


def run_seed(force=False):
    _guard_seed(force)      # must run BEFORE anything touches the database (drop_all / create_all)
    random.seed(2026)
    if force:
        db.drop_all()
    db.create_all()
    if Role.query.first():
        print("Database sudah berisi data. Gunakan --force untuk mengisi ulang.")
        return
    c = Ctx()
    audit._override["t"] = T(START)
    build_master(c)
    db.session.commit()
    simulate(c)
    build_requests(c)
    build_procurement_extras(c)
    build_returns_and_expiry(c)
    adjust_scenarios(c)
    build_current_opnames(c)
    audit._override["t"] = None
    for u in User.query.all():
        u.last_login = None
    db.session.commit()
    notifications.force_sync()
    print(f"Seed selesai: {Item.query.count()} barang, {StockBalance.query.count()} saldo batch, "
          f"{S.StockMovement.query.count()} baris ledger.")


def main():
    """Direct entry point (`python seed.py`): resets and re-seeds the DEMO database.

    Environment selection is shared with app.py / Flask CLI via config.resolve_config (FLASK_ENV, development only
    if unset; unknown values are rejected). The guard in run_seed() refuses production before any DB change.
    """
    from config import ConfigError
    try:
        app = create_app()
        with app.app_context():
            run_seed(force=True)
    except SeedNotAllowed as e:
        print(f"DITOLAK: {e}", file=sys.stderr)
        return 1
    except (ConfigError, RuntimeError) as e:    # unknown FLASK_ENV, or production without SECRET_KEY
        print(f"DITOLAK: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
