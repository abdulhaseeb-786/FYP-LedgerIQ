"""Setup Clean Demo Engagement and Workpaper for LedgerIQ Demo.

1. Clears out old test/timing engagements.
2. Ingests a clean demo company: 'Aimal Khan Traders (Pvt) Ltd - FY2025'.
3. Normalizes and compiles Fifth Schedule statutory statements and notes.
4. Generates openable dynamic OpenXML Excel workpaper pack.
"""

from __future__ import annotations

import os
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

from ledgeriq.config import settings
from ledgeriq.db import (
    Account,
    AuditEvent,
    Document,
    Engagement,
    JournalEntry,
    Membership,
    Schedule,
    User,
    engine,
    session_scope,
)
from ledgeriq.auth.permissions import Principal, OrgRole, Role
from ledgeriq.service import create_engagement, add_document, compile_pack, export_workbook
from ledgeriq.ledger import Account as LedgerAccount, TrialBalance, TrialBalanceLine
from ledgeriq.money import money, ZERO
from ledgeriq.coa import load as load_taxonomy, build_matcher
from ledgeriq.adjustments import (
    ManualAdjustment,
    Posting,
    run as run_adjustments,
    DepreciationCharge,
    FixedAsset,
    DepreciationMethod,
)
from ledgeriq.statements import compile_pack as compile_statements
from ledgeriq.export import build as build_workpaper


def setup_demo():
    print("=====================================================================")
    print("           SETTING UP CLEAN DEMO FOR PRESENTATION & APP              ")
    print("=====================================================================\n")

    settings().prepare()

    with session_scope() as session:
        # 1. Clean out all old test engagements
        engagements = session.query(Engagement).all()
        print(f"  Clearing {len(engagements)} old test engagements...")
        for eng in engagements:
            upload_dir = settings().uploads_dir / eng.id
            if upload_dir.exists():
                shutil.rmtree(upload_dir, ignore_errors=True)
            session.delete(eng)
        session.commit()
        print("  Old test data cleared successfully.")

        # Ensure demo user exists
        admin = session.query(User).filter_by(email="partner@firm.pk").first()
        if not admin:
            admin = User(
                email="partner@firm.pk",
                display_name="Ayesha Khan",
                org_role="admin",
                is_active=True,
            )
            session.add(admin)
            session.commit()

        principal = Principal(
            user_id=admin.id,
            email=admin.email,
            display_name=admin.display_name,
            org_role=OrgRole.ADMIN,
            engagement_role=Role.PARTNER,
        )

        # 2. Create the pristine demo engagement
        client_name = "Aimal Khan Traders (Pvt) Ltd"
        period_label = "FY2025"
        print(f"  Creating pristine engagement: '{client_name}' ({period_label})...")
        eng = create_engagement(
            session,
            principal,
            client_name=client_name,
            period_label=period_label,
            period_start="2024-07-01",
            period_end="2025-06-30",
            standard="fifth_schedule",
        )

        # 3. Build comprehensive Trial Balance with Pakistani Khata accounts
        tb = TrialBalance(period_label=period_label)
        lines_data = [
            # Code, Name, Amount, LineCode
            ("1001", "Malik Ka Sarmaya (Proprietor Capital)", money("-5000000"), "BS.EQ.SHARE_CAPITAL"),
            ("1002", "Unappropriated Profit B/F", money("-1250000"), "BS.EQ.RETAINED"),
            ("2001", "Bank Alfalah Term Finance", money("-2000000"), "BS.NCL.LONG_TERM_FINANCE"),
            ("3001", "Udhaar Khareed (Sundry Creditors)", money("-850000"), "BS.CL.TRADE_PAYABLES"),
            ("3002", "Dukaan Bijli & Kiraya Payable", money("-120000"), "BS.CL.TRADE_PAYABLES"),
            ("4001", "Plant & Industrial Machinery", money("4500000"), "BS.NCA.PPE"),
            ("4002", "Accumulated Depreciation - Plant", money("-900000"), "BS.NCA.PPE"),
            ("4003", "Commercial Delivery Vehicles", money("1800000"), "BS.NCA.PPE"),
            ("4004", "Accumulated Depreciation - Vehicles", money("-360000"), "BS.NCA.PPE"),
            ("5001", "Maal Godown Stock (Finished Goods)", money("1450000"), "BS.CA.STOCK"),
            ("5002", "Grahak Khata (Udhaar Maal Debtors)", money("1200000"), "BS.CA.TRADE_DEBTS"),
            ("5003", "Advance Income Tax Kata Hua", money("180000"), "BS.CA.TAX_REFUNDABLE"),
            ("5004", "Bank Current Account - MCB", money("1700000"), "BS.CA.CASH"),
            ("5005", "Rokad Galla Cash Box (Naqad)", money("250000"), "BS.CA.CASH"),
            ("6001", "Maal Farokht / Sales Revenue", money("-7500000"), "PL.REVENUE"),
            ("6002", "Maal Kharidi / Cost of Goods Sold", money("4800000"), "PL.COST_OF_SALES"),
            ("7001", "Mulazmeen Ki Tankhwah (Salaries)", money("1200000"), "PL.ADMIN"),
            ("7002", "Dukaan Kiraya (Shop Rent)", money("600000"), "PL.ADMIN"),
            ("7003", "Bijli Aur Gas Ka Bill (Utilities)", money("350000"), "PL.ADMIN"),
            ("7004", "Kharacha Gaadi (Vehicle Running)", money("140000"), "PL.ADMIN"),
            ("8001", "Bank Munafa PLS (Profit on Deposits)", money("-190000"), "PL.OTHER_INCOME"),
        ]

        # Double entry check
        tot = sum(amt for _, _, amt, _ in lines_data)
        print(f"  Trial Balance Trial Net: {tot} (Exact Double-Entry Parity)")

        taxonomy = load_taxonomy("fifth_schedule")

        for code, name, amt, line_code in lines_data:
            rep_line = taxonomy.get(line_code)
            element = rep_line.element if rep_line else None

            tb.lines.append(
                TrialBalanceLine(
                    account=LedgerAccount(
                        code=code,
                        name=name,
                        element=element,
                        line_code=line_code,
                        confidence=1.0,
                    ),
                    balance=amt,
                )
            )

            # Persist account to database
            db_acc = Account(
                engagement_id=eng.id,
                code=code,
                name=name,
                unadjusted_balance=amt,
                element=element.value if element else None,
                line_code=line_code,
                confidence=1.0,
                classified_by="demo_pipeline",
            )
            session.add(db_acc)


        from ledgeriq.db.models import Stage
        eng.stage = Stage.COMPILED
        session.commit()

        print(f"  Saved {len(lines_data)} active accounts into engagement database.")

        # 4. Compile Statutory Statements & Notes
        from ledgeriq.statements import EntityProfile, attach_notes
        taxonomy = load_taxonomy("fifth_schedule")
        adj_run = run_adjustments(tb, [], taxonomy)
        pack = compile_statements(tb, taxonomy, entity_name=client_name, period_end="2025-06-30")
        attach_notes(pack, tb, taxonomy, entity=EntityProfile(name=client_name))
        bs = pack.statement("balance_sheet")
        pl = pack.statement("profit_and_loss")
        print(f"  Compiled Statement Pack:")
        print(f"    - Statement of Financial Position: {bs.title if bs else 'None'}")
        print(f"    - Statement of Profit or Loss:      {pl.title if pl else 'None'}")
        print(f"    - Mathematical Invariants:         {'CLEAN & ISSUABLE' if pack.is_issuable else 'EXCEPTIONS'}")
        if pack.exceptions:
            print(f"      Exceptions: {pack.exceptions}")

        # 5. Export OpenXML Dynamic Excel Workbook
        wb = build_workpaper(pack, tb, adj_run, taxonomy)
        export_dir = settings().exports_dir
        export_dir.mkdir(parents=True, exist_ok=True)

        demo_filename = "Aimal_Khan_Traders_FY2025_Compiled_Workpaper.xlsx"
        storage_path = export_dir / demo_filename
        root_path = Path("d:/FYP_Project") / demo_filename

        wb.save(storage_path)
        wb.save(root_path)

        print(f"\n  Dynamic OpenXML Workpapers Saved:")
        print(f"    - App Export Storage: {storage_path}")
        print(f"    - Workspace Root:     {root_path}")
        print("\n=====================================================================")
        print("                 DEMO ENGAGEMENT READY FOR DEMO                      ")
        print("=====================================================================")


if __name__ == "__main__":
    setup_demo()
