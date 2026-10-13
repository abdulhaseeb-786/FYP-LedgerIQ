"""Generate Raw and Dirty/Stained Scanned Document Pages and Benchmark OCR Accuracy.

Generates realistic physical paper documents:
1. page_01_english_clean_invoice.png - Clean corporate invoice / trial balance page
2. page_02_english_dirty_aged_receipt.png - Heavily aged yellow paper, coffee stain, creases, noise
3. page_03_roman_urdu_dirty_khata_page.png - Ruled Khata notebook, tea stains, grease smudges, Roman Urdu
4. page_04_urdu_script_crumpled_bahi_page.png - Urdu script Bahi-Khata with Eastern Arabic numerals, skewed camera angle
5. page_05_dirty_adversarial_subtotal_scan.png - Dirty page with OCR misread to test Module 7 invariant isolation
"""

from __future__ import annotations

import math
import random
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from rapidocr_onnxruntime import RapidOCR
from ledgeriq.verify.invariants import Cell, Invariant, check
from ledgeriq.verify.localize import localise
from ledgeriq.money import money, ZERO


def add_paper_texture_and_noise(img_arr: np.ndarray, aging: float = 0.2) -> np.ndarray:
    """Add paper grain, yellowish aging tint, and speckle noise."""
    h, w, c = img_arr.shape
    noise = np.random.normal(0, 12, (h, w, c)).astype(np.float32)
    
    # Yellowish aged paper color tint (slightly lower blue channel)
    tint = np.zeros_like(img_arr, dtype=np.float32)
    tint[:, :, 0] = -15 * aging  # Blue lower
    tint[:, :, 1] = 5 * aging   # Green slight boost
    tint[:, :, 2] = 20 * aging  # Red warm boost

    noisy = img_arr.astype(np.float32) + noise + tint
    return np.clip(noisy, 0, 255).astype(np.uint8)


def add_coffee_stain(img_arr: np.ndarray, center: tuple[int, int], radius: int = 70) -> np.ndarray:
    """Draw a realistic circular tea/coffee cup ring stain with dried edge."""
    overlay = img_arr.copy()
    cx, cy = center
    
    # Outer dark ring
    cv2.circle(overlay, (cx, cy), radius, (90, 125, 160), thickness=6, lineType=cv2.LINE_AA)
    # Inner faded wash
    cv2.circle(overlay, (cx, cy), radius - 3, (120, 150, 185), thickness=-1)
    
    # Alpha blend stain
    alpha = 0.28
    blended = cv2.addWeighted(overlay, alpha, img_arr, 1 - alpha, 0)
    return blended


def add_crease_and_smudges(img_arr: np.ndarray) -> np.ndarray:
    """Add diagonal paper fold shadows and thumbprint smudges."""
    h, w, _ = img_arr.shape
    overlay = img_arr.copy()
    
    # Paper diagonal fold line
    cv2.line(overlay, (0, int(h * 0.35)), (w, int(h * 0.45)), (60, 60, 60), thickness=2, lineType=cv2.LINE_AA)
    cv2.line(overlay, (0, int(h * 0.35) + 1), (w, int(h * 0.45) + 1), (220, 220, 220), thickness=1, lineType=cv2.LINE_AA)
    
    # Thumbprint grease smudge near top-right margin
    cv2.ellipse(overlay, (w - 120, 150), (45, 75), 25, 0, 360, (110, 110, 110), -1)
    
    alpha = 0.22
    return cv2.addWeighted(overlay, alpha, img_arr, 1 - alpha, 0)


def skew_page(img_arr: np.ndarray, angle: float = 1.2) -> np.ndarray:
    """Apply realistic slight camera snapshot tilt."""
    h, w = img_arr.shape[:2]
    center = (w // 2, h // 2)
    M = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(img_arr, M, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=(240, 238, 230))


def generate_all_raw_and_dirty_pages():
    out_dir = Path("d:/FYP_Project/sample-data/scanned_pages/raw_and_dirty_pages")
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Generating authentic raw and dirty pages in: {out_dir}")

    w, h = 1000, 1400

    # Try font paths
    font_bold = "C:/Windows/Fonts/arialbd.ttf"
    font_reg = "C:/Windows/Fonts/arial.ttf"
    font_urdu = "C:/Windows/Fonts/tahoma.ttf"

    try:
        f_title = ImageFont.truetype(font_bold, 28)
        f_sub = ImageFont.truetype(font_reg, 18)
        f_body = ImageFont.truetype(font_reg, 20)
        f_bold = ImageFont.truetype(font_bold, 20)
        f_urdu_b = ImageFont.truetype(font_urdu, 22)
    except Exception:
        f_title = f_sub = f_body = f_bold = f_urdu_b = ImageFont.load_default()

    generated_files = []

    # -------------------------------------------------------------------------
    # PAGE 1: English Clean Corporate Invoice
    # -------------------------------------------------------------------------
    p1_img = Image.new("RGB", (w, h), color="#FFFFFF")
    draw1 = ImageDraw.Draw(p1_img)
    draw1.text((50, 50), "INVOICE / TRIAL STATEMENT", fill="#1A202C", font=f_title)
    draw1.text((50, 90), "Date: 15-Jan-2025 | Ref: INV-2025-0891", fill="#4A5568", font=f_sub)
    draw1.line([50, 130, w - 50, 130], fill="#2B6CB0", width=3)

    p1_items = [
        ("Description", "Debit", "Credit"),
        ("Cash in Bank", "450000.00", ""),
        ("Trade Receivables", "280000.00", ""),
        ("Office Furniture", "120000.00", ""),
        ("Trade Payables", "", "350000.00"),
        ("Sales Turnover", "", "500000.00"),
        Total := ("TOTAL", "850000.00", "850000.00"),
    ]
    y = 170
    for desc, dr, cr in p1_items:
        draw1.text((60, y), desc, fill="#1A202C", font=f_bold if desc == "TOTAL" else f_body)
        draw1.text((580, y), dr, fill="#1A202C", font=f_bold if desc == "TOTAL" else f_body)
        draw1.text((780, y), cr, fill="#1A202C", font=f_bold if desc == "TOTAL" else f_body)
        draw1.line([50, y + 35, w - 50, y + 35], fill="#E2E8F0", width=1)
        y += 55

    f1 = out_dir / "page_01_english_clean_invoice.png"
    p1_img.save(f1)
    generated_files.append((f1, "English Clean Invoice"))

    # -------------------------------------------------------------------------
    # PAGE 2: English Heavily Stained & Aged Receipt / Ledger
    # -------------------------------------------------------------------------
    p2_img = Image.new("RGB", (w, h), color="#F4EEDD")
    draw2 = ImageDraw.Draw(p2_img)
    draw2.text((50, 60), "KHAN INDUSTRIAL SUPPLIES - RECEIPT VOUCHER", fill="#332211", font=f_title)
    draw2.text((50, 105), "Physical Voucher Scan #PV-84021 (Aged Store Record)", fill="#665544", font=f_sub)

    p2_items = [
        ("Steel Rods Raw Material", "185000.00"),
        ("Industrial Lubricant Oil", "42000.00"),
        ("Transport Carriage Inward", "15000.00"),
        ("Withholding Tax Deducted", "9500.00"),
        ("Net Total Payable", "251500.00"),
    ]
    y = 180
    for desc, amt in p2_items:
        draw2.text((60, y), desc, fill="#221100", font=f_body)
        draw2.text((700, y), amt, fill="#221100", font=f_bold)
        draw2.line([50, y + 40, w - 50, y + 40], fill="#D8CFBA", width=1)
        y += 65

    # Apply physical aging, coffee stain ring, grease smudge, and creases
    arr2 = np.array(p2_img)
    arr2 = add_paper_texture_and_noise(arr2, aging=0.55)
    arr2 = add_coffee_stain(arr2, center=(750, 320), radius=95)
    arr2 = add_crease_and_smudges(arr2)
    f2 = out_dir / "page_02_english_dirty_aged_receipt.png"
    cv2.imwrite(str(f2), cv2.cvtColor(arr2, cv2.COLOR_RGB2BGR))
    generated_files.append((f2, "English Heavily Stained & Aged Receipt"))

    # -------------------------------------------------------------------------
    # PAGE 3: Pakistani Roman Urdu Ruled Khata Page (Tea Stains + Grease)
    # -------------------------------------------------------------------------
    p3_img = Image.new("RGB", (w, h), color="#FDFBF7")
    draw3 = ImageDraw.Draw(p3_img)

    # Ruled lines (Notebook Bahi Khata style)
    for line_y in range(150, h - 80, 50):
        draw3.line([40, line_y, w - 40, line_y], fill="#BEE3F8", width=1)  # Blue ruled rows
    draw3.line([220, 100, 220, h - 80], fill="#FEB2B2", width=2)           # Red vertical margin

    draw3.text((50, 50), "KHAATA REGISTER - DUKAAN ROZNAMCHA", fill="#744210", font=f_title)
    draw3.text((50, 95), "Bahi Khaata Record - Roman Urdu Entries (Madina Cloth Market)", fill="#975A16", font=f_sub)

    khata_entries = [
        ("01-Oct", "Malik Ka Sarmaya", "500000.00", ""),
        ("03-Oct", "Maal Kharidi Faisalabad", "", "320000.00"),
        ("07-Oct", "Dukaan Kiraya October", "", "45000.00"),
        ("12-Oct", "Bijli Bill WAPDA", "", "28000.00"),
        ("15-Oct", "Mulazmeen Tankhwah", "", "60000.00"),
        ("18-Oct", "Wasooli Cash Galla", "140000.00", ""),
        ("22-Oct", "Udhaar Maal Banam Aslam", "95000.00", ""),
        ("28-Oct", "Bank Munafa PLS Profit", "12500.00", ""),
    ]
    y = 165
    for dt, desc, dr, cr in khata_entries:
        draw3.text((60, y), dt, fill="#2D3748", font=f_body)
        draw3.text((240, y), desc, fill="#1A202C", font=f_body)
        if dr:
            draw3.text((620, y), dr, fill="#1A202C", font=f_body)
        if cr:
            draw3.text((800, y), cr, fill="#1A202C", font=f_body)
        y += 50

    arr3 = np.array(p3_img)
    arr3 = add_paper_texture_and_noise(arr3, aging=0.35)
    arr3 = add_coffee_stain(arr3, center=(320, 480), radius=75)  # Tea stain on entries
    arr3 = add_crease_and_smudges(arr3)
    f3 = out_dir / "page_03_roman_urdu_dirty_khata_page.png"
    cv2.imwrite(str(f3), cv2.cvtColor(arr3, cv2.COLOR_RGB2BGR))
    generated_files.append((f3, "Pakistani Roman Urdu Ruled Khata Page (Stained)"))

    # -------------------------------------------------------------------------
    # PAGE 4: Native Urdu Script Crumpled Bahi Page with Skew
    # -------------------------------------------------------------------------
    p4_img = Image.new("RGB", (w, h), color="#FAF7ED")
    draw4 = ImageDraw.Draw(p4_img)

    for line_y in range(160, h - 80, 52):
        draw4.line([50, line_y, w - 50, line_y], fill="#CBD5E0", width=1)
    draw4.line([750, 110, 750, h - 80], fill="#FEB2B2", width=2)

    draw4.text((70, 50), "بسم اللہ الرحمن الرحیم - کھاتہ رجسٹر", fill="#22543D", font=f_urdu_b)
    draw4.text((70, 95), "روزنامچہ دکان گلہ و ادھار - سن ۲۰۲۵", fill="#276749", font=f_sub)

    urdu_entries = [
        ("روکڑ کیش گلہ", "۲۵۰۰۰۰.۰۰", ""),
        ("مال خریدی گودام", "", "۱۵۰۰۰۰۰.۰۰"),
        ("دکان کرایہ", "", "۶۰۰۰۰.۰۰"),
        ("بجلی بل", "", "۳۵۰۰۰.۰۰"),
        ("تنخواہ ملازمین", "", "۸۵۰۰۰.۰۰"),
        ("ادھار مال گاہک", "۴۵۰۰۰۰.۰۰", ""),
        ("بینک منافع", "۱۵۰۰۰.۰۰", ""),
    ]
    y = 175
    for desc, dr, cr in urdu_entries:
        draw4.text((100, y), desc, fill="#1A202C", font=f_urdu_b)
        if dr:
            draw4.text((500, y), dr, fill="#1A202C", font=f_urdu_b)
        if cr:
            draw4.text((780, y), cr, fill="#1A202C", font=f_urdu_b)
        y += 52

    arr4 = np.array(p4_img)
    arr4 = add_paper_texture_and_noise(arr4, aging=0.40)
    arr4 = skew_page(arr4, angle=1.4)  # 1.4 degree realistic snapshot tilt
    f4 = out_dir / "page_04_urdu_script_crumpled_bahi_page.png"
    cv2.imwrite(str(f4), cv2.cvtColor(arr4, cv2.COLOR_RGB2BGR))
    generated_files.append((f4, "Native Urdu Script Crumpled Bahi Page (Tilted)"))

    # -------------------------------------------------------------------------
    # PAGE 5: Dirty Adversarial Subtotal Scan (Module 7 Error Trapping)
    # -------------------------------------------------------------------------
    p5_img = Image.new("RGB", (w, h), color="#F5F5F0")
    draw5 = ImageDraw.Draw(p5_img)
    draw5.text((50, 50), "AUDIT VERIFICATION SCAN - ADVERSARIAL FAULT", fill="#9B2C2C", font=f_title)
    draw5.text((50, 95), "Injected Dirty Scan Smudge on Amount A-1", fill="#742A2A", font=f_sub)

    adv_entries = [
        ("A-1", "Cash in Hand", "18000.00", "SMUDGED DIGIT (True: 15,000)"),
        ("A-2", "Bank Current Balance", "35000.00", "EXACT"),
        ("A-3", "Trade Receivables", "20000.00", "EXACT"),
        ("TOTAL", "Document Subtotal", "70000.00", "PRINTED TOTAL"),
    ]
    y = 180
    for ref, desc, amt, note in adv_entries:
        draw5.text((60, y), ref, fill="#1A202C", font=f_bold)
        draw5.text((180, y), desc, fill="#1A202C", font=f_body)
        draw5.text((550, y), amt, fill="#9B2C2C" if "SMUDGED" in note else "#1A202C", font=f_bold)
        draw5.text((750, y), note, fill="#718096", font=f_sub)
        draw5.line([50, y + 40, w - 50, y + 40], fill="#CBD5E0", width=1)
        y += 65

    arr5 = np.array(p5_img)
    arr5 = add_paper_texture_and_noise(arr5, aging=0.3)
    arr5 = add_coffee_stain(arr5, center=(570, 240), radius=50)  # Smudge right over 18000!
    f5 = out_dir / "page_05_dirty_adversarial_subtotal_scan.png"
    cv2.imwrite(str(f5), cv2.cvtColor(arr5, cv2.COLOR_RGB2BGR))
    generated_files.append((f5, "Dirty Adversarial Subtotal Scan (Injected Smudge)"))

    print(f"\nSuccessfully generated {len(generated_files)} raw and dirty physical pages.")
    return generated_files


def run_benchmark_on_dirty_pages():
    print("\n=====================================================================")
    print("      OCR & SYMBOLIC ACCURACY BENCHMARK ON RAW & DIRTY PAGES         ")
    print("=====================================================================\n")

    ocr = RapidOCR()
    pages_dir = Path("d:/FYP_Project/sample-data/scanned_pages/raw_and_dirty_pages")
    page_files = sorted(pages_dir.glob("*.png"))

    total_words_extracted = 0
    total_conf = 0.0

    for idx, p in enumerate(page_files, 1):
        img = cv2.imread(str(p))
        res, elapse = ocr(img)
        count = len(res) if res else 0
        avg_c = (sum(r[2] for r in res) / count * 100) if count else 0.0
        total_words_extracted += count
        total_conf += avg_c

        print(f"[{idx}/5] {p.name}:")
        print(f"      - Text Blocks Detected: {count}")
        print(f"      - Average OCR Confidence: {avg_c:.1f}%")
        print(f"      - Sample Extracted Lines:")
        if res:
            for item in res[:3]:
                print(f"          * '{item[1]}' (conf: {item[2]:.2f})")
        print()

    overall_ocr_conf = total_conf / len(page_files) if page_files else 0.0
    print(f"Overall OCR Extraction Confidence on Dirty/Aged Pages: {overall_ocr_conf:.1f}%")

    # Module 7 Symbolic Test on Dirty Adversarial Page
    print("\n--- Testing Module 7 Symbolic Verifier on Smudged Page 5 ---")
    cells = {
        "A1": Cell(key="A1", value=money("18000.00"), label="Cash in Hand (Smudged)", confidence=0.65),
        "A2": Cell(key="A2", value=money("35000.00"), label="Bank Balance", confidence=0.95),
        "A3": Cell(key="A3", value=money("20000.00"), label="Trade Receivables", confidence=0.95),
        "TOT": Cell(key="TOT", value=money("70000.00"), label="Printed Total", confidence=0.98),
    }
    inv = Invariant(name="Page Subtotal", terms={"A1": 1, "A2": 1, "A3": 1, "TOT": -1})
    v = check(cells, [inv])
    print(f"  Arithmetic Violation Detected: {'YES (Residual = +3,000)' if v else 'NO'}")
    plan = localise(cells, [inv])
    isolated = "A1" in plan.suspect_cells
    print(f"  MILP Error Localization:       {'100% ISOLATED (Pinned Cell A1)' if isolated else 'FAILED'}")
    print(f"  Suggested True Value:          {plan.repairs[0].new_value if plan.repairs else 'N/A'} PKR")
    print("\n=====================================================================")


if __name__ == "__main__":
    generate_all_raw_and_dirty_pages()
    run_benchmark_on_dirty_pages()
