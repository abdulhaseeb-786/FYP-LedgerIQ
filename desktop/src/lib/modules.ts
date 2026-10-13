import { BookOpen, Landmark, Package, Receipt } from "lucide-react";

import type { Screen } from "../views/Workspace";

/**
 * What each review check is, in one place.
 *
 * This used to be written twice: once as prose on the ingest screen and once
 * as a `blurb` prop at each module's own call site. They drifted, which is how
 * a product ends up describing the same check two different ways on two
 * screens and teaching a new user that neither description is authoritative.
 *
 * The wording rule for everything in this file: say what the check *does to
 * the client's records*, not what the algorithm is. "Matches every line on the
 * bank statement to the cash book" is actionable to an auditor on their first
 * day; "runs a bipartite matching solver" is not, however true it is.
 */
export interface ModuleSpec {
  /** The name a person uses for this check. */
  title: string;
  /** The firm's module code. Kept, but never the label -- nobody arrives knowing it. */
  code: string;
  screen: Screen;
  icon: typeof Landmark;
  /** What the check does, for the ingest cards and the pre-run screen. */
  produces: string;
  /** The documents it cannot run without, named as the ingest screen names them. */
  needs: string[];
  /** Dataset kinds behind `needs`, in the same order. */
  kinds: string[];
  /** What lands on screen when it finishes. Sets the expectation before the wait. */
  yields: string;
}

export const MODULES: ModuleSpec[] = [
  {
    title: "Bank reconciliation",
    code: "M4",
    screen: "bank",
    icon: Landmark,
    produces:
      "Matches every line on the bank statement to the cash book and lists what does not agree.",
    needs: ["Bank statement", "Cash book"],
    kinds: ["bank_statement", "cash_book"],
    yields:
      "A reconciliation statement bridging the two balances, plus every unmatched item on either side with the rows behind it.",
  },
  {
    title: "Three-way matching",
    code: "M6",
    screen: "three-way",
    icon: Package,
    produces:
      "Checks supplier invoices against what was ordered and what actually arrived.",
    needs: ["Purchase orders", "Goods received notes", "Supplier invoices"],
    kinds: ["purchase_orders", "goods_received", "supplier_invoices"],
    yields:
      "Every invoice that is short-delivered, over-billed, priced against no order, or has no goods received note at all — with the quantities converted to a common unit first.",
  },
  {
    title: "Tax review",
    code: "M5",
    screen: "tax",
    icon: Receipt,
    produces:
      "Recomputes withholding and sales tax on the rates that applied at the time, and compares.",
    needs: ["Vendor payment register", "Purchase register"],
    kinds: ["payment_register", "purchase_register"],
    yields:
      "Each section of the Ordinance the payments fall under, what was deducted, what should have been, and the exposure where the two differ.",
  },
  {
    title: "Journal testing",
    code: "M8",
    screen: "journals",
    icon: BookOpen,
    produces:
      "Looks over every entry for round numbers, weekend postings and unusual digit patterns.",
    needs: ["General ledger"],
    kinds: ["general_ledger"],
    yields:
      "The entries worth a second look, each with the reason it was flagged — not a risk score with nothing behind it.",
  },
];

export function moduleFor(screen: Screen): ModuleSpec | undefined {
  return MODULES.find((entry) => entry.screen === screen);
}
