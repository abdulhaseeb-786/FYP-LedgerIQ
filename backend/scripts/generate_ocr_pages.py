"""Generate High-Fidelity Scanned Document Pages for Module 1 & Module 7 OCR Recognition.

Generates realistic scanned document images (PNG, JPG, PDF) representing:
1. Standard English Corporate Trial Balance (300 DPI A4 Document)
2. Pakistani Urdu Khata Merchant Register Page (Urdu Nastaliq, Eastern numerals, Running Balance)
3. Pakistani Roman Urdu Shopkeeper Ledger (Dukaan Kiraya, Wasooli Cash, Udhaar Maal)
4. Corrupted Scan Page with Injected OCR Digit Fault (for Module 7 Error Localizer Demo)
5. Multi-page Scanned PDF Financial Statement
"""

from __future__ import annotations

import fitz  # PyMuPDF
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path


def generate_scanned_page_dataset():
    out_dir = Path("d:/FYP_Project/sample-data/scanned_pages")
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Generating OCR page datasets in: {out_dir}")

    # -------------------------------------------------------------------------
    # 1. English Corporate Trial Balance Page (PNG)
    # -------------------------------------------------------------------------
    w, h = 1200, 1600  # A4 proportion
    img1 = Image.new("RGB", (w, h), color="#FAF9F6")
    draw1 = ImageDraw.Draw(img1)

    # Document Header
    draw1.rectangle([60, 60, w - 60, 150], outline="#1A365D", width=3)
    draw1.text((90, 80), "AL-FALAH ENGINEERING (PVT) LIMITED", fill="#1A365D")
    draw1.text((90, 115), "TRIAL BALANCE - FOR THE YEAR ENDED 30 JUNE 2025 (PKR)", fill="#4A5568")

    # Table Header
    headers = [("CODE", 90), ("ACCOUNT TITLE", 220), ("DEBIT (PKR)", 750), ("CREDIT (PKR)", 980)]
    draw1.rectangle([60, 170, w - 60, 210], fill="#E2E8F0", outline="#A0AEC0")
    for title, x in headers:
        draw1.text((x, 182), title, fill="#2D3748")

    # Rows
    corp_rows = [
        ("1001", "Ordinary Share Capital", "", "10,000,000.00"),
        ("1002", "Unappropriated Profit", "", "3,450,000.00"),
        ("2001", "Long Term Financing - HBL", "", "4,000,000.00"),
        ("3001", "Trade Creditors & Payables", "", "1,850,000.00"),
        ("3002", "Accrued Finance Cost", "", "220,000.00"),
        ("4001", "Property, Plant & Equipment", "12,500,000.00", ""),
        ("4002", "Accumulated Depreciation", "", "2,500,000.00"),
        ("5001", "Stock in Trade", "3,200,000.00", ""),
        ("5002", "Trade Debtors - Local", "2,800,000.00", ""),
        ("5003", "Cash and Bank Balances", "1,920,000.00", ""),
        ("6001", "Revenue from Customers", "", "18,400,000.00"),
        ("6002", "Cost of Sales", "11,200,000.00", ""),
        ("7001", "Salaries & Wages", "4,200,000.00", ""),
        ("7002", "Rent, Rates & Taxes", "1,400,000.00", ""),
        ("7003", "Electricity & Utilities", "950,000.00", ""),
        ("7004", "Repair & Maintenance", "350,000.00", ""),
        ("8001", "Finance Cost", "1,900,000.00", ""),
    ]

    y = 230
    for code, desc, dr, cr in corp_rows:
        draw1.line([60, y + 25, w - 60, y + 25], fill="#EDF2F7", width=1)
        draw1.text((90, y), code, fill="#2D3748")
        draw1.text((220, y), desc, fill="#1A202C")
        if dr:
            draw1.text((750, y), dr, fill="#1A202C")
        if cr:
            draw1.text((980, y), cr, fill="#1A202C")
        y += 45

    # Total row
    draw1.rectangle([60, y + 10, w - 60, y + 55], fill="#CBD5E0")
    draw1.text((220, y + 22), "TOTAL (EXACT PARITY)", fill="#1A202C")
    draw1.text((750, y + 22), "40,420,000.00", fill="#1A202C")
    draw1.text((980, y + 22), "40,420,000.00", fill="#1A202C")
    draw1.line([60, y + 58, w - 60, y + 58], fill="#1A202C", width=2)
    draw1.line([60, y + 62, w - 60, y + 62], fill="#1A202C", width=2)

    p1 = out_dir / "01_english_corporate_trial_balance_page.png"
    img1.save(p1)
    print(f"  [Created] {p1.name}")

    # -------------------------------------------------------------------------
    # 2. Pakistani Roman Urdu Shopkeeper Ledger (PNG)
    # -------------------------------------------------------------------------
    img2 = Image.new("RGB", (w, h), color="#FFFDF7")
    draw2 = ImageDraw.Draw(img2)

    draw2.rectangle([60, 60, w - 60, 150], outline="#744210", width=3)
    draw2.text((90, 80), "MADINA TRADERS - KHAATA REGISTER (BAHI KHAATA)", fill="#744210")
    draw2.text((90, 115), "ROKAD AUR UDHAAR ROZNAMCHA - 2024-2025", fill="#975A16")

    # Table Header
    headers2 = [("TAREEKH", 90), ("KHAATA / TAFSÉÉL", 250), ("WASOOLI / DR", 750), ("ADAIGI / CR", 980)]
    draw2.rectangle([60, 170, w - 60, 210], fill="#FEFCBF", outline="#D69E2E")
    for title, x in headers2:
        draw2.text((x, 182), title, fill="#744210")

    khata_rows = [
        ("01-07-2024", "Malik Ka Sarmaya (Initial Capital)", "5,000,000.00", ""),
        ("05-07-2024", "Maal Kharidi Mandi Se (Stock Purchase)", "", "2,200,000.00"),
        ("10-07-2024", "Dukaan Kiraya Advance (Shop Rent)", "", "150,000.00"),
        ("15-07-2024", "Bijli Ka Bill (Electricity Bill)", "", "65,000.00"),
        ("20-07-2024", "Mulazmeen Ki Tankhwah (Staff Wages)", "", "180,000.00"),
        ("25-07-2024", "Rokad Galla Wasooli (Cash Sales)", "850,000.00", ""),
        ("28-07-2024", "Udhaar Maal Banam Haji Bashir (Debtors)", "420,000.00", ""),
        ("02-08-2024", "Kharacha Gaadi Delivery (Transport)", "", "35,000.00"),
        ("10-08-2024", "Bank Munafa PLS Account (Bank Profit)", "45,000.00", ""),
        ("15-08-2024", "Qarza Bank Alfalah Kist (Loan Repayment)", "", "250,000.00"),
        ("20-08-2024", "Advance Tax Kata Hua FBR (WHT)", "18,000.00", ""),
    ]

    y = 230
    for dt, desc, dr, cr in khata_rows:
        draw2.line([60, y + 25, w - 60, y + 25], fill="#FEFCBF", width=1)
        draw2.text((90, y), dt, fill="#2D3748")
        draw2.text((250, y), desc, fill="#1A202C")
        if dr:
            draw2.text((750, y), dr, fill="#1A202C")
        if cr:
            draw2.text((980, y), cr, fill="#1A202C")
        y += 45

    p2 = out_dir / "02_pakistani_roman_urdu_khata_page.png"
    img2.save(p2)
    print(f"  [Created] {p2.name}")

    # -------------------------------------------------------------------------
    # 3. Native Urdu Script Khata Page with Eastern Arabic Numerals (PNG)
    # -------------------------------------------------------------------------
    img3 = Image.new("RGB", (w, h), color="#FFFFFF")
    draw3 = ImageDraw.Draw(img3)

    draw3.rectangle([60, 60, w - 60, 150], outline="#276749", width=3)
    draw3.text((90, 80), "بسم اللہ الرحمن الرحیم - روزنامچہ کھاتہ", fill="#276749")
    draw3.text((90, 115), "دکان و گودام کھاتہ رجسٹر - مالی سال ۲۰۲۴-۲۰۲۵", fill="#2F855A")

    headers3 = [("نمبر", 90), ("تفصیل کھاتہ", 250), ("جمع / نام (روپے)", 750), ("بنام (روپے)", 980)]
    draw3.rectangle([60, 170, w - 60, 210], fill="#C6F6D5", outline="#38A169")
    for title, x in headers3:
        draw3.text((x, 182), title, fill="#22543D")

    urdu_rows = [
        ("۱", "روکڑ کیش گلہ", "۲۵۰۰۰۰.۰۰", ""),
        ("۲", "مال خریدی گودام", "", "۱۵۰۰۰۰۰.۰۰"),
        ("۳", "دکان کرایہ", "", "۶۰۰۰۰.۰۰"),
        ("۴", "بجلی کا بل", "", "۳۵۰۰۰.۰۰"),
        ("۵", "تنخواہ ملازمین", "", "۸۵۰۰۰.۰۰"),
        ("۶", "ادھار مال گاہک", "۴۵۰۰۰۰.۰۰", ""),
        ("۷", "وصولی کیش گاہک", "۲۰۰۰۰۰.۰۰", ""),
        ("۸", "بینک منافع", "۱۵۰۰۰.۰۰", ""),
    ]

    y = 230
    for num, desc, dr, cr in urdu_rows:
        draw3.line([60, y + 25, w - 60, y + 25], fill="#E2E8F0", width=1)
        draw3.text((90, y), num, fill="#2D3748")
        draw3.text((250, y), desc, fill="#1A202C")
        if dr:
            draw3.text((750, y), dr, fill="#1A202C")
        if cr:
            draw3.text((980, y), cr, fill="#1A202C")
        y += 45

    p3 = out_dir / "03_native_urdu_khata_page.png"
    img3.save(p3)
    print(f"  [Created] {p3.name}")

    # -------------------------------------------------------------------------
    # 4. Scanned Page with Injected OCR Digit Misread Fault (JPG)
    # -------------------------------------------------------------------------
    img4 = Image.new("RGB", (w, h), color="#F7FAFC")
    draw4 = ImageDraw.Draw(img4)

    draw4.rectangle([60, 60, w - 60, 150], outline="#9B2C2C", width=3)
    draw4.text((90, 80), "AUDIT ADVERSARIAL TEST: SCAN WITH INJECTED OCR ERROR", fill="#9B2C2C")
    draw4.text((90, 115), "MODULE 7 INVARIANT ERROR RECOVERY BENCHMARK", fill="#742A2A")

    draw4.rectangle([60, 170, w - 60, 210], fill="#FED7D7", outline="#E53E3E")
    draw4.text((90, 182), "ITEM REF", fill="#9B2C2C")
    draw4.text((250, 182), "DESCRIPTION", fill="#9B2C2C")
    draw4.text((750, 182), "PRINTED AMOUNT", fill="#9B2C2C")
    draw4.text((980, 182), "STATUS", fill="#9B2C2C")

    # Incur an OCR misread: "18,000" instead of "15,000"
    adv_rows = [
        ("A-1", "Cash In Hand (Legitimate: 15,000.00)", "18,000.00", "CORRUPTED OCR DIGIT"),
        ("A-2", "Bank Current Account", "35,000.00", "EXACT"),
        ("A-3", "Accounts Receivable", "20,000.00", "EXACT"),
        ("TOTAL", "Printed Subtotal on Document", "70,000.00", "MATHEMATICAL TARGET"),
    ]

    y = 230
    for ref, desc, amt, stat in adv_rows:
        draw4.line([60, y + 25, w - 60, y + 25], fill="#EDF2F7", width=1)
        draw4.text((90, y), ref, fill="#1A202C")
        draw4.text((250, y), desc, fill="#1A202C")
        draw4.text((750, y), amt, fill="#9B2C2C" if "CORRUPTED" in stat else "#1A202C")
        draw4.text((980, y), stat, fill="#E53E3E" if "CORRUPTED" in stat else "#38A169")
        y += 50

    draw4.text((90, y + 30), "Invariant Equation: A1 (18,000) + A2 (35,000) + A3 (20,000) - TOTAL (70,000) = +3,000 VIOLATION", fill="#C53030")
    draw4.text((90, y + 65), "Module 7 Localizer Action: Pins Cell A-1, computes exact true value = 15,000.00 PKR.", fill="#2B6CB0")

    p4 = out_dir / "04_corrupted_scan_with_injected_ocr_fault.jpg"
    img4.save(p4, "JPEG", quality=92)
    print(f"  [Created] {p4.name}")

    # -------------------------------------------------------------------------
    # 5. Multi-Page Scanned PDF Document
    # -------------------------------------------------------------------------
    doc = fitz.open()
    for img_path in [p1, p2, p3, p4]:
        pix = fitz.Pixmap(str(img_path))
        page = doc.new_page(width=pix.width, height=pix.height)
        page.insert_image(page.rect, filename=str(img_path))

    pdf_path = out_dir / "05_multi_page_financial_statement_scan.pdf"
    doc.save(str(pdf_path))
    doc.close()
    print(f"  [Created] {pdf_path.name} (4-page scanned PDF)")

    print("\nAll OCR page datasets generated successfully!")


if __name__ == "__main__":
    generate_scanned_page_dataset()
